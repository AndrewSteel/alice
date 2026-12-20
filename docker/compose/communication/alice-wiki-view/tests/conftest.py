"""Fixtures: the app is called in-process over HTTP (ASGI) with fakes for the register (wiki files in memory),
the database (users, sources) and alice-search-tools; JWTs are signed with a throwaway RSA key pair."""
from __future__ import annotations

import time

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app import main, wiki as W
from app.config import Settings

USERS = {
    "admin": ("a1310000-0000-0000-0000-00000000a001", "admin"),
    "haushalt": ("a1310000-0000-0000-0000-00000000a002", "haushalt"),
    "guest": ("a1310000-0000-0000-0000-00000000a003", "guest"),
}
ORG, CONTRACT, ACCOUNT, SEC = "p-aaaaaaaaaa", "p-bbbbbbbbbb", "p-cccccccccc", "p-dddddddddd"
OLD = "p-oooooooooo"
S_DOC, S_MAIL, S_ATT, S_DEL = "a1b2c3d4e5f6", "b1b2c3d4e5f6", "c1b2c3d4e5f6", "d1b2c3d4e5f6"
IBAN = "DE89 3704 0044 0532 0130 00"


def page(typ, pid, title, body, aliases=(), idents=(), sources=(), merged=()):
    import yaml
    fm = {"type": typ, "id": pid, "title": title, "aliases": list(aliases)}
    if idents:
        fm["idents"] = list(idents)
    fm["sources"] = list(sources)
    if merged:
        fm["merged_ids"] = list(merged)
    fm["schema"] = 1
    return f"---\n{yaml.safe_dump(fm, allow_unicode=True, sort_keys=False)}---\n# {title}\n{body}"


def files() -> dict[str, str]:
    stmt = lambda text, state="fact", sid="11111111", src=S_DOC, extra="": (
        f"- {text} [Quelle](src:{src}) <!-- s={sid} state={state}{extra} -->")
    return {
        "wiki/README.md": "readme", "wiki/SCHEMA.md": "schema",
        "wiki/LINT.md": "# Wiki-Lint-Bericht\n\n- Zeitpunkt: 2026-01-03 00:30 (Europe/Berlin)\n\n## Zu prüfen\n"
                        f"- Seite [Stadtwerke](page:{ORG}) und [weg](page:p-zzzzzzzzzz)\n",
        "wiki/index.md": "---\ntype: index\nid: idx-start\ntitle: Wiki\nschema: 1\n---\n# Wiki\n\n"
                         "- [Organisationen](page:idx-organization)\n",
        f"wiki/organizations/stadtwerke-{ORG[2:]}.md": page(
            "organization", ORG, "Stadtwerke Musterstadt GmbH",
            "\n## Verträge\n" + stmt(f"Strom, siehe [Vertrag X](page:{CONTRACT}) und [alt](page:{OLD})") + "\n"
            + stmt("Preis 35 €", "contradiction", "22222222", S_MAIL, " date=2026-01") + "\n"
            + "- **Veraltet:** Preis 30 € [Quelle](src:" + S_DEL + ") <!-- s=33333333 state=outdated by=22222222 -->\n"
            + stmt("Vermutung", "hypothesis", "44444444", "ffffffffffff") + "\n"
            + "- Ohne Kommentar <!-- kaputt --> [Quelle](src:" + S_DOC + ")\n"
            + "Normaler Text <script>alert(1)</script> [x](javascript:alert(1))\n",
            aliases=["Stadtwerke", "华为"], sources=[S_DOC, S_MAIL, S_DEL, "ffffffffffff"]),
        f"wiki/contracts/strom-{CONTRACT[2:]}.md": page(
            "contract", CONTRACT, "Stromvertrag", "\n## Details\n" + stmt("Läuft bis 2027") + "\n",
            merged=[OLD], sources=[S_DOC]),
        f"wiki/accounts/konto-{ACCOUNT[2:]}.md": page(
            "account", ACCOUNT, "Girokonto", "\n## Allgemein\n" + stmt("Konto …3000") + "\n",
            idents=[W._h("iban", "DE89370400440532013000")], sources=[S_DOC]),
        f"wiki/securities/etf-{SEC[2:]}.md": page(
            "security", SEC, "World ETF", "\n## Allgemein\n" + stmt("Ein ETF") + "\n", idents=["isin:LU2082999306"]),
        "wiki/topics/kaputt-eeeeeeeeee.md": "kein frontmatter\n\nText mit Seitenlink [x](page:" + ORG + ")",
    }


class FakeRegistry:
    def __init__(self):
        self.files = files()
        self.down = False
        self.reads = 0

    async def tree(self):
        if self.down:
            raise W.Unavailable("Register nicht erreichbar")
        return {"files": {p: str(hash(t)) for p, t in self.files.items()}}

    async def read_files(self, paths):
        self.reads += len(paths)
        return {p: self.files.get(p) for p in paths}


class FakePool:
    def __init__(self):
        self.roles = {uid: role for uid, role in USERS.values()}
        self.active = True
        self.fail_sources = False
        self.known = {
            S_DOC: dict(kind="document", title="Rechnung 01/2026", deleted=False, path="documents/a1b2.md", date="2026-01-05"),
            S_MAIL: dict(kind="email", title="Preisänderung", deleted=False, path="mails/b1.md", date="2026-02-01"),
            S_ATT: dict(kind="document", title="Anhang.pdf", deleted=False, path="documents/c1.md", date="2026-02-01"),
            S_DEL: dict(kind="document", title="Alt", deleted=True, path="deleted/d1.md", date="2025-01-01"),
        }

    backlog = 0
    fail_backlog = False
    fail_users = False

    async def fetchval(self, sql, *args):
        if self.fail_backlog:
            raise OSError("db down")
        return self.backlog

    async def fetchrow(self, sql, *args):
        if "alice.users" in sql:
            if self.fail_users:
                raise OSError("db down")
            role = self.roles.get(args[0])
            return None if role is None else {"id": args[0], "username": "u", "role": role, "is_active": self.active}
        if "alice.sources" in sql:
            k = self.known.get(args[0])
            return {"path": k["path"]} if k else None

    async def fetch(self, sql, ids):
        if self.fail_sources:
            raise OSError("db down")
        import datetime
        return [{"id": i, **{k: v for k, v in self.known[i].items() if k != "date"},
                 "locked": False, "date": datetime.date.fromisoformat(self.known[i]["date"])}
                for i in ids if i in self.known]


class FakeSearch:
    def __init__(self):
        self.down = False
        self.calls = []
        self.text = "Zeile\n" * 3

    async def details(self, user_id, source_id, offset=0):
        self.calls.append((user_id, source_id, offset))
        if self.down:
            raise W.Unavailable("Such-Dienst nicht erreichbar")
        if source_id == S_DEL:
            return {"error": "deleted", "message": "gelöscht"}
        if source_id not in ("a1b2c3d4e5f6", S_MAIL, S_ATT):
            return {"error": "not_found", "message": "nein"}
        out = {"source_id": source_id, "kind": "email" if source_id == S_MAIL else "document", "title": "T",
               "summary": "Zusammenfassung", "text": self.text if not offset else "Rest", "metadata": {}}
        if source_id == S_MAIL:
            out["mail"] = {"from": "a@b.de", "to": "c@d.de"}
            out["attachments"] = [{"filename": "Anhang.pdf", "type": "application/pdf", "source_id": S_ATT}]
        if source_id == S_ATT:
            out["parent_mails"] = [{"source_id": S_MAIL, "title": "Preisänderung"}]
        if source_id == "a1b2c3d4e5f6" and not offset:
            out.update(text_truncated=True, next_offset=100)
        return out


@pytest.fixture(scope="session")
def keys(tmp_path_factory):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    pub = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    path = tmp_path_factory.mktemp("keys") / "jwt_public.pem"
    path.write_bytes(pub)
    return priv, str(path)


def token(priv, role="haushalt", exp_in=3600):
    now = int(time.time())
    return jwt.encode({"user_id": USERS[role][0], "role": role, "iat": now, "exp": now + exp_in}, priv, algorithm="RS256")


class Env:
    def __init__(self, client, svc, registry, pool, search, priv):
        self.client, self.svc, self.registry, self.pool, self.search, self.priv = client, svc, registry, pool, search, priv

    def get(self, path, role="haushalt", **kw):
        headers = {"Authorization": f"Bearer {token(self.priv, role)}"} if role else {}
        return self.client.get(path, headers=headers, **kw)


@pytest.fixture
async def env(keys):
    priv, pub = keys
    registry, pool, search = FakeRegistry(), FakePool(), FakeSearch()
    settings = Settings(jwt_public_key_path=pub, max_age_seconds=3600, lint_stale_hours=36)
    svc = main.Service(settings, pool, registry, search)
    main.app.state.svc = svc
    transport = httpx.ASGITransport(app=main.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
        yield Env(client, svc, registry, pool, search, priv)
