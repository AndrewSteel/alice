"""PDF passwords (PROJ-155): list kept by the register, encrypted at rest.

- The password is stored encrypted only (Fernet, key from PDF_PASSWORD_KEY); a keyed hash (`fingerprint`)
  makes duplicates impossible without plain text in the database.
- The list never contains plain text; `reveal` and `candidates` do (only called by the admin interface and
  by the processing stages over the internal network).
- A new or changed password puts every source that failed with "PDF ist passwortgeschützt" in the extract
  and thumbnail stage back to pending (AK-21–26).
- Passwords never appear in logs, events or error messages.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import time

import asyncpg

logger = logging.getLogger("alice-source-registry")

PROTECTED_MESSAGE = "PDF ist passwortgeschützt"
RETRY_STAGES = ("extract", "thumbnail")
MAX_PASSWORD = 256
MAX_LABEL = 100


class KeyProblem(Exception):
    """Key missing or wrong: the stored passwords cannot be read (EC-8)."""


class Duplicate(Exception):
    def __init__(self, label: str | None):
        super().__init__("Dieses Passwort ist schon gespeichert")
        self.label = label


def _check(password: str | None, label: str | None) -> tuple[str | None, str | None]:
    from .service import Invalid

    if password is not None and (len(password) == 0 or len(password) > MAX_PASSWORD):
        raise Invalid(f"Das Passwort muss 1 bis {MAX_PASSWORD} Zeichen lang sein")
    if label is not None:
        label = label.strip() or None
        if label and len(label) > MAX_LABEL:
            raise Invalid(f"Die Bezeichnung darf höchstens {MAX_LABEL} Zeichen lang sein")
    return password, label


class PdfPasswordMixin:
    # ---------------------------------------------------------------- crypto
    def _fernet(self):
        from cryptography.fernet import Fernet

        key = (self.s.pdf_password_key or "").strip()
        if not key:
            raise KeyProblem("Der Schlüssel für PDF-Passwörter ist nicht gesetzt")
        try:
            return Fernet(key.encode())
        except Exception:
            raise KeyProblem("Der Schlüssel für PDF-Passwörter ist ungültig") from None

    def _encrypt(self, password: str) -> tuple[str, str]:
        f = self._fernet()
        raw = base64.urlsafe_b64decode(self.s.pdf_password_key.strip().encode())
        fingerprint = hmac.new(raw, password.encode("utf-8"), hashlib.sha256).hexdigest()
        return f.encrypt(password.encode("utf-8")).decode(), fingerprint

    def _decrypt(self, token: str) -> str | None:
        from cryptography.fernet import InvalidToken

        try:
            return self._fernet().decrypt(token.encode()).decode("utf-8")
        except InvalidToken:
            return None

    def _key_ok(self) -> bool:
        try:
            self._fernet()
            return True
        except KeyProblem:
            return False

    # ---------------------------------------------------------------- list
    async def pdf_pw_list(self) -> dict:
        async with self.pool.acquire() as con:
            rows = await con.fetch(
                "SELECT p.id, p.label, p.created_at, p.updated_at, "
                "(SELECT count(*) FROM alice.source_pdf_passwords s WHERE s.password_id = p.id) AS decrypted "
                "FROM alice.pdf_passwords p ORDER BY p.created_at, p.id LIMIT 1000")
        items = [{"id": r["id"], "label": r["label"], "decrypted_count": r["decrypted"],
                  "created_at": r["created_at"].isoformat(), "updated_at": r["updated_at"].isoformat()}
                 for r in rows]
        return {"key_ok": self._key_ok(), "items": items}

    async def pdf_pw_reveal(self, pw_id: int) -> dict:
        from .service import NotFound

        async with self.pool.acquire() as con:
            token = await con.fetchval("SELECT password_enc FROM alice.pdf_passwords WHERE id = $1", pw_id)
        if token is None:
            raise NotFound("Eintrag nicht gefunden")
        plain = self._decrypt(token)
        if plain is None:
            raise KeyProblem("Der Schlüssel für PDF-Passwörter passt nicht zu den gespeicherten Passwörtern")
        return {"id": pw_id, "password": plain}

    # ---------------------------------------------------------------- write
    async def _duplicate_label(self, con, fingerprint: str, exclude: int | None):
        return await con.fetchrow("SELECT id, label FROM alice.pdf_passwords WHERE fingerprint = $1 "
                                  "AND ($2::bigint IS NULL OR id <> $2)", fingerprint, exclude)

    async def pdf_pw_create(self, password: str, label: str | None, admin: str) -> dict:
        password, label = _check(password, label)
        enc, fp = self._encrypt(password)
        async with self.pool.acquire() as con:
            try:
                async with con.transaction():
                    if (dup := await self._duplicate_label(con, fp, None)):
                        raise Duplicate(dup["label"])
                    pw_id = await con.fetchval(
                        "INSERT INTO alice.pdf_passwords (password_enc, fingerprint, label, created_by) "
                        "VALUES ($1, $2, $3, $4) RETURNING id", enc, fp, label, admin)
            except asyncpg.UniqueViolationError:  # lost the race against a second admin (EC-6)
                dup = await self._duplicate_label(con, fp, None)
                raise Duplicate(dup["label"] if dup else None) from None
        retried = await self.pdf_pw_retry_blocked(admin)
        logger.info("PDF password entry %s created by %s, %d sources set to retry", pw_id, admin, retried)
        return {"id": pw_id, "retried": retried}

    async def pdf_pw_update(self, pw_id: int, password: str | None, label: str | None, label_given: bool,
                            admin: str) -> dict:
        from .service import NotFound

        password, label = _check(password, label)
        retried = 0
        async with self.pool.acquire() as con:
            async with con.transaction():
                row = await con.fetchrow("SELECT id, fingerprint FROM alice.pdf_passwords WHERE id = $1 "
                                         "FOR UPDATE", pw_id)
                if row is None:
                    raise NotFound("Eintrag nicht gefunden")
                changed_pw = False
                if password is not None:
                    enc, fp = self._encrypt(password)
                    if fp != row["fingerprint"]:
                        if (dup := await self._duplicate_label(con, fp, pw_id)):
                            raise Duplicate(dup["label"])
                        try:
                            await con.execute("UPDATE alice.pdf_passwords SET password_enc = $2, fingerprint = $3, "
                                              "updated_at = NOW() WHERE id = $1", pw_id, enc, fp)
                        except asyncpg.UniqueViolationError:
                            dup = await self._duplicate_label(con, fp, pw_id)
                            raise Duplicate(dup["label"] if dup else None) from None
                        changed_pw = True
                if label_given:
                    await con.execute("UPDATE alice.pdf_passwords SET label = $2, updated_at = NOW() "
                                      "WHERE id = $1", pw_id, label)
        if changed_pw:
            retried = await self.pdf_pw_retry_blocked(admin)
        logger.info("PDF password entry %s changed by %s (password changed: %s), %d sources set to retry",
                    pw_id, admin, changed_pw, retried)
        return {"id": pw_id, "retried": retried}

    async def pdf_pw_delete(self, pw_id: int) -> dict:
        from .service import NotFound

        async with self.pool.acquire() as con:
            n = await con.fetchval("SELECT count(*) FROM alice.source_pdf_passwords WHERE password_id = $1", pw_id)
            deleted = await con.execute("DELETE FROM alice.pdf_passwords WHERE id = $1", pw_id)
        if deleted.endswith(" 0"):
            raise NotFound("Eintrag nicht gefunden")
        logger.info("PDF password entry %s deleted (%d sources had used it)", pw_id, n)
        return {"id": pw_id, "decrypted_count": n}

    # ---------------------------------------------------------------- retry
    async def pdf_pw_retry_blocked(self, admin: str) -> int:
        """Extract/thumbnail stages that ended with "PDF ist passwortgeschützt" → pending, attempts 0,
        one event per source (AK-21, AK-22, AK-25)."""
        message = f"Neuversuch nach neuem PDF-Passwort (von {admin})"
        pushes: dict[str, dict[str, float]] = {}
        sources: set[str] = set()
        async with self.pool.acquire() as con:
            async with con.transaction():
                rows = await con.fetch(
                    "UPDATE alice.source_stages ss SET state = 'pending', attempts = 0, last_error = NULL, "
                    "next_retry_at = NULL, rebuild_run = NULL FROM alice.sources s "
                    "WHERE s.id = ss.source_id AND NOT s.deleted AND ss.stage = ANY($1::text[]) "
                    "AND ss.state = 'failed_permanent' AND ss.last_error = $2 "
                    "RETURNING ss.source_id, ss.stage", list(RETRY_STAGES), PROTECTED_MESSAGE)
                for r in rows:
                    sources.add(r["source_id"])
                    pushes.setdefault(r["stage"], {})[r["source_id"]] = time.time()
                for sid in sorted(sources):
                    await self._event(con, sid, "info", "pdf_password_retry", message)
        for stage, items in pushes.items():
            await self.queue.push(stage, items)
        return len(sources)

    # ---------------------------------------------------------------- processing stages
    async def pdf_pw_candidates(self, source_id: str) -> dict:
        """All passwords in clear text, the one that opened this source last first."""
        async with self.pool.acquire() as con:
            await self._source(con, source_id)
            rows = await con.fetch(
                "SELECT p.id, p.password_enc FROM alice.pdf_passwords p "
                "LEFT JOIN alice.source_pdf_passwords s ON s.password_id = p.id AND s.source_id = $1 "
                "ORDER BY (s.source_id IS NULL), p.id", source_id)
        out = []
        for r in rows:
            plain = self._decrypt(r["password_enc"])
            if plain is None:
                raise KeyProblem("Der Schlüssel für PDF-Passwörter passt nicht zu den gespeicherten Passwörtern")
            out.append({"id": r["id"], "password": plain})
        return {"items": out}

    async def pdf_pw_used(self, source_id: str, password_id: int, stage: str) -> dict:
        async with self.pool.acquire() as con:
            await self._source(con, source_id)
            async with con.transaction():
                label = await con.fetchval("SELECT label FROM alice.pdf_passwords WHERE id = $1", password_id)
                exists = await con.fetchval("SELECT 1 FROM alice.pdf_passwords WHERE id = $1", password_id)
                if not exists:
                    return {"recorded": False}  # deleted meanwhile (EC-5)
                await con.execute(
                    "INSERT INTO alice.source_pdf_passwords (source_id, password_id) VALUES ($1, $2) "
                    "ON CONFLICT (source_id) DO UPDATE SET password_id = EXCLUDED.password_id, updated_at = NOW()",
                    source_id, password_id)
                if stage == "extract":
                    msg = (f"Mit PDF-Passwort ‚{label}‘ entschlüsselt" if label
                           else "Mit gespeichertem PDF-Passwort entschlüsselt")
                    await self._event(con, source_id, "info", "pdf_decrypted", msg)
        return {"recorded": True}
