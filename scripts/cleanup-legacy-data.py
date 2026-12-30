#!/usr/bin/env python3
"""PROJ-182: backup and removal of the data of the old system.

  scripts/cleanup-legacy-data.py backup --target DIR       back up the three databases and the n8n/Kanboard folders
  scripts/cleanup-legacy-data.py verify --target DIR [--restore-test]
  scripts/cleanup-legacy-data.py [--area A ...] [--backup DIR]            dry run (default): changes nothing
  scripts/cleanup-legacy-data.py --delete --area A [--area B ...] [--backup DIR]   delete exactly these areas

Areas: weaviate, redis, columns, databases, folders, thumbnails, images.
Nothing is deleted without --delete AND at least one --area. Databases and folders are only deleted
with a valid backup (--backup DIR). Deleting is not reversible and is started by a human only.

Configuration comes from the environment, credentials are never printed:
  WEAVIATE_URL (http://weaviate:8080), WEAVIATE_API_KEY (optional), REDIS_URL (redis://redis:6379/0),
  REDIS_PASSWORD (optional), LEGACY_WARM_ROOT (/srv/warm), LEGACY_ALICE_DB (alice),
  LEGACY_PSQL / LEGACY_PG_DUMP / LEGACY_PG_RESTORE (command lines, default psql / pg_dump / pg_restore;
  connection via PGHOST/PGUSER/PGPASSWORD... or e.g. "docker exec -i postgres psql -U user"),
  LEGACY_DOCKER (docker).
Exit code: 0 success / nothing to do, 1 aborted or failed, 2 wrong usage.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import shlex
import shutil
import socket
import subprocess
import sys
import tarfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlparse
from urllib.request import Request, urlopen

AREAS = ("weaviate", "redis", "columns", "databases", "folders", "thumbnails", "images")

WEAVIATE_DELETE = ("Document", "Invoice", "BankStatement", "BankTransaction", "Contract", "SecuritySettlement",
                   "Email", "Image")
WEAVIATE_KEEP = ("DocumentChunk", "EmailChunk", "ImageChunk", "HAIntent", "AliceMemory")
REDIS_PREFIX = "alice:dms:"
COLUMNS = ("suggested_type", "sort_order")
COLUMN_INDEX = "idx_dms_watched_folders_sort_order"
DB_DELETE = ("n8nmemory", "finance", "kanboard")
DB_KEEP = ("alice", "postgres")
ROLE_DELETE = "kanboard"
ROLE_KEEP = "n8n"
BACKUP_FOLDERS = ("n8n", "kanboard")
N8N_EXCLUDED = ("cache", "data/config")  # cache and the encryption key file (AK-11), relative to the n8n folder
INBOX = "n8n/inbox"
OLD_THUMBNAILS = ("documents", "thumbnails")
IMAGES = ("n8nio/n8n", "kanboard/kanboard")
MANIFEST, SUMS = "MANIFEST.json", "SHA256SUMS"


class Abort(Exception):
    """Aborted with a reason; exit code 1."""


# ------------------------------------------------------------------ configuration
class Env:
    def __init__(self, environ):
        e = environ
        self.weaviate_url = (e.get("WEAVIATE_URL") or "http://weaviate:8080").rstrip("/")
        self.weaviate_key = e.get("WEAVIATE_API_KEY", "")
        self.redis_url = e.get("REDIS_URL") or "redis://redis:6379/0"
        self.redis_password = e.get("REDIS_PASSWORD", "")
        self.warm = Path(e.get("LEGACY_WARM_ROOT") or "/srv/warm")
        self.alice_db = e.get("LEGACY_ALICE_DB") or "alice"
        self.psql = shlex.split(e.get("LEGACY_PSQL") or "psql")
        self.pg_dump = shlex.split(e.get("LEGACY_PG_DUMP") or "pg_dump")
        self.pg_restore = shlex.split(e.get("LEGACY_PG_RESTORE") or "pg_restore")
        self.docker = shlex.split(e.get("LEGACY_DOCKER") or "docker")
        if str(self.warm.resolve()) == "/":
            raise Abort("LEGACY_WARM_ROOT darf nicht / sein.")


def human(n: int | None) -> str:
    if n is None:
        return "–"
    size = float(n)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if size < 1024 or unit == "TiB":
            return f"{int(size)} B" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return str(n)


def first_line(text: str) -> str:
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    return (lines[0] if lines else "")[:200]


# ------------------------------------------------------------------ Weaviate
def wv(env: Env, method: str, path: str, body=None):
    headers = {"Content-Type": "application/json"}
    if env.weaviate_key:
        headers["Authorization"] = f"Bearer {env.weaviate_key}"
    data = json.dumps(body).encode() if body is not None else None
    req = Request(env.weaviate_url + path, data=data, method=method, headers=headers)
    try:
        with urlopen(req, timeout=30) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else None)
    except HTTPError as exc:
        return exc.code, None
    except (URLError, OSError, ValueError) as exc:
        raise Abort(f"Weaviate nicht erreichbar ({exc.__class__.__name__}).") from None


def weaviate_classes(env: Env) -> list[str]:
    status, data = wv(env, "GET", "/v1/schema")
    if status != 200 or not isinstance(data, dict):
        raise Abort(f"Weaviate antwortet mit Status {status} auf das Schema.")
    return sorted(c["class"] for c in data.get("classes") or [])


def weaviate_count(env: Env, cls: str) -> int:
    assert cls in WEAVIATE_DELETE  # the class name is put into the query: only fixed names
    status, data = wv(env, "POST", "/v1/graphql", {"query": "{ Aggregate { %s { meta { count } } } }" % cls})
    try:
        return int(data["data"]["Aggregate"][cls][0]["meta"]["count"])
    except (TypeError, KeyError, IndexError, ValueError):
        raise Abort(f"Weaviate: Anzahl der Collection {cls} nicht lesbar (Status {status}).") from None


# ------------------------------------------------------------------ Redis (minimal RESP client)
class Redis:
    def __init__(self, env: Env):
        u = urlparse(env.redis_url)
        password = unquote(u.password) if u.password else env.redis_password
        try:
            self.sock = socket.create_connection((u.hostname or "localhost", u.port or 6379), timeout=15)
            self.f = self.sock.makefile("rb")
            if password:
                self.cmd(*(["AUTH", unquote(u.username), password] if u.username else ["AUTH", password]))
            db = (u.path or "").lstrip("/")
            if db:
                self.cmd("SELECT", db)
            self.cmd("PING")
        except OSError as exc:
            raise Abort(f"Redis nicht erreichbar ({exc.__class__.__name__}).") from None

    def close(self):
        self.sock.close()

    def cmd(self, *args):
        parts = [a if isinstance(a, bytes) else str(a).encode() for a in args]
        self.sock.sendall(b"*%d\r\n" % len(parts) + b"".join(b"$%d\r\n%s\r\n" % (len(p), p) for p in parts))
        return self._read()

    def _read(self):
        line = self.f.readline()
        if not line:
            raise Abort("Redis: Verbindung abgebrochen.")
        kind, rest = line[:1], line[1:-2]
        if kind == b"+":
            return rest.decode()
        if kind == b"-":
            raise Abort(f"Redis meldet einen Fehler: {rest.decode(errors='replace')[:80]}")
        if kind == b":":
            return int(rest)
        if kind == b"$":
            n = int(rest)
            return None if n < 0 else self.f.read(n + 2)[:-2]
        if kind == b"*":
            n = int(rest)
            return None if n < 0 else [self._read() for _ in range(n)]
        raise Abort("Redis: unerwartete Antwort.")

    def scan(self, match: str, count: int = 1000):
        """SCAN in batches (never KEYS): yields lists of keys."""
        cursor = b"0"
        while True:
            cursor, keys = self.cmd("SCAN", cursor, "MATCH", match, "COUNT", count)
            yield keys
            if cursor == b"0":
                return


def redis_keys(env: Env) -> int:
    r = Redis(env)
    try:
        seen: set[bytes] = set()
        for batch in r.scan(REDIS_PREFIX + "*"):
            seen.update(batch)
        return len(seen)
    finally:
        r.close()


# ------------------------------------------------------------------ PostgreSQL / Docker helpers
def run_tool(cmd: list[str], what: str, stdin=None, input_text: str | None = None, stdout=subprocess.PIPE):
    try:
        return subprocess.run(cmd, stdin=stdin, input=input_text, stdout=stdout, stderr=subprocess.PIPE,
                              text=True, check=False)
    except FileNotFoundError:
        raise Abort(f"{what}: Programm '{cmd[0]}' nicht gefunden.") from None


def psql(env: Env, db: str, sql: str) -> list[list[str]]:
    r = run_tool(env.psql + ["-X", "-q", "-A", "-t", "-F", "\t", "-v", "ON_ERROR_STOP=1", "-d", db, "-c", sql],
                 "PostgreSQL")
    if r.returncode != 0:
        raise Abort(f"PostgreSQL ({db}) nicht erreichbar oder Fehler: {first_line(r.stderr)}")
    return [ln.split("\t") for ln in r.stdout.splitlines() if ln != ""]


def docker(env: Env, *args: str) -> str:
    r = run_tool(env.docker + list(args), "Docker")
    if r.returncode != 0:
        raise Abort(f"Docker nicht erreichbar oder Fehler: {first_line(r.stderr)}")
    return r.stdout


def container_mounts(env: Env) -> list[tuple[str, list[str]]]:
    ids = docker(env, "ps", "-a", "-q", "--no-trunc").split()
    if not ids:
        return []
    out = docker(env, "inspect", "--format", "{{.Name}}|{{range .Mounts}}{{.Source}};{{end}}", *ids)
    result = []
    for line in out.splitlines():
        name, _, sources = line.partition("|")
        result.append((name.lstrip("/"), [s for s in sources.split(";") if s]))
    return result


def containers_mounting(env: Env, folder: Path) -> list[str]:
    """Containers with a mount at the folder or inside it (a mount of a parent does not count)."""
    forms = {os.path.normpath(str(folder)), os.path.realpath(folder)}
    hits = []
    for name, sources in container_mounts(env):
        for src in sources:
            s = os.path.normpath(src)
            if any(s == f or s.startswith(f + "/") for f in forms):
                hits.append(name)
                break
    return hits


# ------------------------------------------------------------------ filesystem helpers
def tree_stats(path: Path) -> tuple[int, int, list[str]]:
    """(files, bytes, problems): problems are directories that cannot be read or modified (EC-4)."""
    files = total = 0
    problems: list[str] = []
    if not path.exists():
        return 0, 0, problems

    def onerror(exc):
        problems.append(f"{exc.filename}: nicht lesbar")

    for root, dirs, names in os.walk(path, onerror=onerror):
        if not os.access(root, os.R_OK | os.W_OK | os.X_OK):
            problems.append(f"{os.path.relpath(root, path.parent)}: keine Rechte zum Löschen")
        for n in names:
            try:
                total += os.lstat(os.path.join(root, n)).st_size
                files += 1
            except OSError:
                problems.append(f"{os.path.relpath(os.path.join(root, n), path.parent)}: nicht lesbar")
    return files, total, problems


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def norm_hash(value: str) -> str:
    v = (value or "").strip().lower()
    return v[len("sha256:"):] if v.startswith("sha256:") else v


# ------------------------------------------------------------------ areas
class Report:
    def __init__(self):
        self.items: list[tuple[str, str, str]] = []  # label, count text, size text
        self.unknown: list[str] = []
        self.notes: list[str] = []

    @property
    def empty(self) -> bool:
        return not self.items


class Area:
    name = ""
    title = ""
    needs_backup = False

    def inspect(self, env: Env) -> Report:
        raise NotImplementedError

    def blockers(self, env: Env, report: Report) -> list[str]:
        """Reasons why deleting would abort (checked for all selected areas before the first deletion)."""
        return []

    def delete(self, env: Env, report: Report) -> list[str]:
        raise NotImplementedError


class WeaviateArea(Area):
    name, title = "weaviate", "Weaviate-Collections"

    def inspect(self, env):
        r = Report()
        present = weaviate_classes(env)
        for cls in WEAVIATE_DELETE:
            if cls in present:
                r.items.append((cls, f"{weaviate_count(env, cls)} Objekte", "–"))
        r.unknown = [c for c in present if c not in WEAVIATE_DELETE and c not in WEAVIATE_KEEP]
        return r

    def delete(self, env, report):
        done = []
        for cls, _, _ in report.items:
            assert cls in WEAVIATE_DELETE
            status, _ = wv(env, "DELETE", f"/v1/schema/{cls}")
            if status not in (200, 204, 404):
                raise Abort(f"Weaviate: Collection {cls} nicht gelöscht (Status {status}).")
            done.append(f"Collection {cls} gelöscht")
        return done


class RedisArea(Area):
    name, title = "redis", f"Redis-Schlüssel mit Präfix {REDIS_PREFIX}"

    def inspect(self, env):
        r = Report()
        n = redis_keys(env)
        if n:
            r.items.append((REDIS_PREFIX + "*", f"{n} Schlüssel", "–"))
        return r

    def delete(self, env, report):
        redis = Redis(env)
        deleted = 0
        try:
            for batch in redis.scan(REDIS_PREFIX + "*"):
                keys = [k for k in batch if k.startswith(REDIS_PREFIX.encode())]
                if keys:  # UNLINK frees the memory in the background; SCAN never blocks Redis
                    deleted += redis.cmd("UNLINK", *keys)
        finally:
            redis.close()
        return [f"{deleted} Schlüssel gelöscht"]


class ColumnsArea(Area):
    name, title = "columns", "Spalten in alice.dms_watched_folders"

    def inspect(self, env):
        r = Report()
        cols = [row[0] for row in psql(
            env, env.alice_db,
            "SELECT column_name FROM information_schema.columns WHERE table_schema='alice' "
            "AND table_name='dms_watched_folders' AND column_name IN ('suggested_type','sort_order') ORDER BY 1")]
        idx = psql(env, env.alice_db, f"SELECT 1 FROM pg_indexes WHERE schemaname='alice' AND indexname='{COLUMN_INDEX}'")
        rows = int(psql(env, env.alice_db, "SELECT count(*) FROM alice.dms_watched_folders")[0][0]) if cols else 0
        for c in cols:
            r.items.append((f"Spalte {c}", f"{rows} Zeilen betroffen", "–"))
        if idx:
            r.items.append((f"Index {COLUMN_INDEX}", "1", "–"))
        return r

    def delete(self, env, report):
        psql(env, env.alice_db,
             "ALTER TABLE alice.dms_watched_folders DROP COLUMN IF EXISTS suggested_type, "
             f"DROP COLUMN IF EXISTS sort_order; DROP INDEX IF EXISTS alice.{COLUMN_INDEX}")
        return ["Spalten und Index entfernt"]


class DatabasesArea(Area):
    name, title = "databases", "PostgreSQL-Datenbanken und Datenbanknutzer"
    needs_backup = True

    def _state(self, env):
        dbs = {row[0]: int(row[1]) for row in psql(
            env, "postgres", "SELECT datname, pg_database_size(oid) FROM pg_database WHERE NOT datistemplate")}
        roles = [row[0] for row in psql(env, "postgres", "SELECT rolname FROM pg_roles")]
        return dbs, roles

    def inspect(self, env):
        r = Report()
        dbs, roles = self._state(env)
        for db in DB_DELETE:
            if db in dbs:
                r.items.append((f"Datenbank {db}", "1", human(dbs[db])))
        if ROLE_DELETE in roles:
            r.items.append((f"Datenbanknutzer {ROLE_DELETE}", "1", "–"))
        r.unknown = [d for d in dbs if d not in DB_DELETE and d not in DB_KEEP]
        if ROLE_KEEP in roles:  # EC-5
            r.notes.append(f"Der Datenbanknutzer {ROLE_KEEP} bleibt bestehen (Administrator von PostgreSQL, "
                           "kann nicht gelöscht werden).")
        return r

    def blockers(self, env, report):
        out = []
        present = [i[0].split(" ", 1)[1] for i in report.items if i[0].startswith("Datenbank ")]
        for db in present:
            for row in psql(env, "postgres",
                            "SELECT coalesce(usename,''), coalesce(application_name,''), coalesce(client_addr::text,'lokal') "
                            f"FROM pg_stat_activity WHERE datname='{db}' AND pid <> pg_backend_pid()"):
                out.append(f"Verbindung auf Datenbank {db}: Nutzer {row[0]}, Anwendung '{row[1]}', von {row[2]}")
        if any(i[0] == f"Datenbanknutzer {ROLE_DELETE}" for i in report.items):
            for row in psql(env, "postgres",
                            "SELECT coalesce(datname,''), coalesce(application_name,''), coalesce(client_addr::text,'lokal') "
                            f"FROM pg_stat_activity WHERE usename='{ROLE_DELETE}' AND pid <> pg_backend_pid()"):
                out.append(f"Verbindung des Datenbanknutzers {ROLE_DELETE} auf '{row[0]}' ('{row[1]}', {row[2]})")
        return out

    def delete(self, env, report):
        done = []
        for label, _, _ in report.items:
            if label.startswith("Datenbank "):
                db = label.split(" ", 1)[1]
                assert db in DB_DELETE
                psql(env, "postgres", f'DROP DATABASE IF EXISTS "{db}"')
                done.append(f"Datenbank {db} gelöscht")
        if any(i[0] == f"Datenbanknutzer {ROLE_DELETE}" for i in report.items):
            psql(env, "postgres", f'DROP ROLE IF EXISTS "{ROLE_DELETE}"')
            done.append(f"Datenbanknutzer {ROLE_DELETE} gelöscht")
        return done


def known_hashes(env: Env) -> set[str]:
    return {norm_hash(row[0]) for row in psql(env, env.alice_db, "SELECT hash FROM alice.sources")}


def unknown_inbox_files(env: Env) -> list[str]:
    inbox = env.warm / INBOX
    if not inbox.is_dir():
        return []
    known = known_hashes(env)
    unknown = []
    for root, _, names in os.walk(inbox):
        for n in sorted(names):
            p = Path(root) / n
            try:
                ok = sha256_file(p) in known
            except OSError:
                ok = False
            if not ok:
                unknown.append(str(p.relative_to(env.warm)))
    return sorted(unknown)


def remove_tree(path: Path) -> None:
    if path.is_symlink():
        raise Abort(f"{path} ist ein symbolischer Link, wird nicht gelöscht.")
    shutil.rmtree(path)


class FoldersArea(Area):
    name, title = "folders", "Ordner von n8n und Kanboard"
    needs_backup = True

    def inspect(self, env):
        r = Report()
        for name in BACKUP_FOLDERS:
            p = env.warm / name
            if p.exists() or p.is_symlink():
                files, size, _ = tree_stats(p)
                r.items.append((str(p), f"{files} Dateien", human(size)))
        return r

    def blockers(self, env, report):
        out = []
        for label, _, _ in report.items:
            p = Path(label)
            if p.is_symlink():
                out.append(f"{p} ist ein symbolischer Link")
            out += [f"Ordner {p.name} wird eingebunden von Container {c}" for c in containers_mounting(env, p)]
            out += [f"Rechte fehlen: {m}" for m in tree_stats(p)[2][:10]]
        if report.items and not os.access(env.warm, os.W_OK | os.X_OK):
            out.append(f"Rechte fehlen: {env.warm} ist nicht beschreibbar")
        out += [f"Datei {f} in Alice nicht als Quelle bekannt (Bereich gesperrt)" for f in unknown_inbox_files(env)]
        return out

    def delete(self, env, report):
        done = []
        for label, _, _ in report.items:
            remove_tree(Path(label))
            done.append(f"{label} gelöscht")
        return done


class ThumbnailsArea(Area):
    name, title = "thumbnails", "alte Vorschaubilder"

    def _path(self, env):
        return env.warm.joinpath(*OLD_THUMBNAILS)

    def inspect(self, env):
        r = Report()
        p = self._path(env)
        if p.exists() or p.is_symlink():
            files, size, _ = tree_stats(p)
            r.items.append((str(p), f"{files} Dateien", human(size)))
        return r

    def blockers(self, env, report):
        out = []
        for label, _, _ in report.items:
            p = Path(label)
            if p.is_symlink():
                out.append(f"{p} ist ein symbolischer Link")
            out += [f"Ordner {p} wird eingebunden von Container {c}" for c in containers_mounting(env, p)]
            out += [f"Rechte fehlen: {m}" for m in tree_stats(p)[2][:10]]
        return out

    def delete(self, env, report):
        done = []
        for label, _, _ in report.items:
            remove_tree(Path(label))
            done.append(f"{label} gelöscht")
        return done


class ImagesArea(Area):
    name, title = "images", "Docker-Images"

    def inspect(self, env):
        r = Report()
        out = docker(env, "image", "ls", "--format", "{{.Repository}}\t{{.Tag}}\t{{.ID}}\t{{.Size}}")
        for line in out.splitlines():
            repo, tag, image_id, size = (line.split("\t") + ["", "", "", ""])[:4]
            if repo in IMAGES:
                ref = f"{repo}:{tag}" if tag and tag != "<none>" else image_id
                r.items.append((ref, "1", size or "–"))
        return r

    def blockers(self, env, report):
        out = []
        for ref, _, _ in report.items:
            names = docker(env, "ps", "-a", "--filter", f"ancestor={ref}", "--format", "{{.Names}}").split()
            out += [f"Image {ref} wird von Container {n} benutzt" for n in names]
        return out

    def delete(self, env, report):
        done = []
        for ref, _, _ in report.items:
            docker(env, "image", "rm", ref)
            done.append(f"Image {ref} gelöscht")
        return done


ALL_AREAS: dict[str, Area] = {a.name: a for a in (WeaviateArea(), RedisArea(), ColumnsArea(), DatabasesArea(),
                                                  FoldersArea(), ThumbnailsArea(), ImagesArea())}


# ------------------------------------------------------------------ backup
def table_counts(env: Env, db: str) -> dict[str, int]:
    rows = psql(env, db,
                "SELECT table_schema||'.'||table_name, (xpath('/row/c/text()', query_to_xml(format("
                "'select count(*) as c from %I.%I', table_schema, table_name), false, true, '')))[1]::text::bigint "
                "FROM information_schema.tables WHERE table_type='BASE TABLE' "
                "AND table_schema NOT IN ('pg_catalog','information_schema') ORDER BY 1")
    return {r[0]: int(r[1]) for r in rows}


def watched_paths(env: Env) -> list[str]:
    return [row[0] for row in psql(env, env.alice_db, "SELECT path FROM alice.dms_watched_folders")]


def inside(path: str, parent: str) -> bool:
    forms_p = {os.path.normpath(path), os.path.realpath(path)}
    forms_q = {os.path.normpath(parent), os.path.realpath(parent)}
    return any(a == b or a.startswith(b.rstrip("/") + "/") for a in forms_p for b in forms_q)


def tar_folder(src: Path, dest: Path, excluded: tuple[str, ...]) -> None:
    def keep(info: tarfile.TarInfo):
        rel = info.name.split("/", 1)[1] if "/" in info.name else ""
        if any(rel == e or rel.startswith(e + "/") for e in excluded):
            return None
        return info

    with tarfile.open(dest, "w:gz") as tf:
        tf.add(src, arcname=src.name, filter=keep)


def dump_database(env: Env, db: str, dest: Path) -> None:
    with open(dest, "wb") as out:
        r = run_tool(env.pg_dump + ["-Fc", "--no-owner", "--no-acl", "-d", db], "pg_dump", stdout=out)
    if r.returncode != 0:
        raise Abort(f"Sicherung der Datenbank {db} fehlgeschlagen: {first_line(r.stderr)}")


def sums_text(files: list[dict]) -> str:
    return "".join(f"{f['sha256']}  {f['name']}\n" for f in files)


def verify_backup(env: Env, target: Path, manifest: dict, restore_test: bool) -> list[str]:
    """Problems of a backup (empty list = valid)."""
    problems: list[str] = []
    files = manifest.get("files") or []
    expected = [f"db-{d}.dump" for d in DB_DELETE] + [f"folder-{f}.tar.gz" for f in BACKUP_FOLDERS]
    names = [f["name"] for f in files]
    for e in expected:
        if e not in names:
            problems.append(f"{e} fehlt in der Sicherung")
    for f in files:
        p = target / f["name"]
        if not p.is_file():
            problems.append(f"{f['name']} fehlt")
            continue
        if p.stat().st_size != f["size"] or sha256_file(p) != f["sha256"]:
            problems.append(f"Prüfsumme stimmt nicht: {f['name']}")
            continue
        if p.stat().st_mode & 0o077:
            problems.append(f"{f['name']} ist für andere Nutzer lesbar")
        if f["name"].endswith(".tar.gz"):
            try:
                with tarfile.open(p, "r:gz") as tf:
                    members = [m.name for m in tf]
                if f["name"] == "folder-n8n.tar.gz":
                    for m in members:
                        rel = m.split("/", 1)[1] if "/" in m else ""
                        if any(rel == e or rel.startswith(e + "/") for e in N8N_EXCLUDED):
                            problems.append(f"{f['name']} enthält {m} (muss fehlen)")
            except (tarfile.TarError, OSError, EOFError) as exc:
                problems.append(f"Archiv {f['name']} nicht lesbar ({exc.__class__.__name__})")
        else:
            with open(p, "rb") as fh:
                r = run_tool(env.pg_restore + ["--list"], "pg_restore", stdin=fh)
            if r.returncode != 0:
                problems.append(f"Archiv {f['name']} nicht lesbar")
    sums = target / SUMS
    if not sums.is_file() or sums.read_text() != sums_text(files):
        if (target / MANIFEST).exists() or sums.exists():  # during the backup the lists are written afterwards
            problems.append(f"{SUMS} fehlt oder passt nicht zum Inhalt")
    if target.stat().st_mode & 0o077:
        problems.append("Zielordner ist für andere Nutzer zugänglich")
    if restore_test and not problems:
        problems += restore_check(env, target, manifest)
    return problems


def restore_check(env: Env, target: Path, manifest: dict) -> list[str]:
    problems = []
    for db in DB_DELETE:
        scratch = f"legacy_verify_{secrets.token_hex(4)}"
        psql(env, "postgres", f'CREATE DATABASE "{scratch}"')
        try:
            with open(target / f"db-{db}.dump", "rb") as fh:
                r = run_tool(env.pg_restore + ["--no-owner", "--no-acl", "--exit-on-error", "-d", scratch],
                             "pg_restore", stdin=fh)
            if r.returncode != 0:
                problems.append(f"Einspielen von {db} fehlgeschlagen: {first_line(r.stderr)}")
                continue
            got = table_counts(env, scratch)
            want = manifest["databases"][db]["tables"]
            if got != want:
                diff = sorted(set(got) ^ set(want) | {t for t in got if t in want and got[t] != want[t]})
                problems.append(f"Einspielen von {db}: Tabellen/Zeilen weichen ab ({', '.join(diff[:5])})")
        finally:
            psql(env, "postgres", f'DROP DATABASE IF EXISTS "{scratch}"')
    return problems


def load_manifest(target: Path) -> dict:
    p = target / MANIFEST
    if not p.is_file():
        raise Abort(f"Keine gültige Sicherung in {target}: {MANIFEST} fehlt.")
    try:
        manifest = json.loads(p.read_text())
    except ValueError:
        raise Abort(f"Keine gültige Sicherung in {target}: {MANIFEST} nicht lesbar.") from None
    if not manifest.get("complete"):
        raise Abort(f"Keine gültige Sicherung in {target}: unvollständig.")
    return manifest


def backup(env: Env, target_arg: str) -> None:
    target = Path(os.path.abspath(target_arg))
    # nothing is written before all checks passed (AK-9, EC-3)
    for p in watched_paths(env):
        if inside(str(target), p):
            raise Abort(f"Zielordner {target} liegt im überwachten Ordner {p}. Es wurde nichts geschrieben.")
    for name in BACKUP_FOLDERS:
        if inside(str(target), str(env.warm / name)):
            raise Abort(f"Zielordner {target} liegt in {env.warm / name}, das gelöscht werden soll. "
                        "Es wurde nichts geschrieben.")
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise Abort(f"Zielordner {target} existiert und ist nicht leer. Es wurde nichts geschrieben.")
    parent = target if target.exists() else Path(os.path.dirname(target))
    if not parent.is_dir() or not os.access(parent, os.W_OK | os.X_OK):
        raise Abort(f"Zielordner {target} ist nicht beschreibbar. Es wurde nichts geschrieben.")
    sizes = [int(r[1]) for r in psql(env, "postgres", "SELECT datname, pg_database_size(oid) FROM pg_database "
                                     f"WHERE datname IN ({','.join(repr(d) for d in DB_DELETE)})")]
    present_dbs = {r[0] for r in psql(env, "postgres", "SELECT datname FROM pg_database")}
    for db in DB_DELETE:
        if db not in present_dbs:
            raise Abort(f"Datenbank {db} existiert nicht, die Sicherung wäre unvollständig.")
    folders = {}
    for name in BACKUP_FOLDERS:
        p = env.warm / name
        if not p.is_dir():
            raise Abort(f"Ordner {p} existiert nicht, die Sicherung wäre unvollständig.")
        files, size, problems = tree_stats(p)
        if problems:
            raise Abort(f"Ordner {name} nicht vollständig lesbar: {problems[0]}")
        folders[name] = size
    need = sum(sizes) + sum(folders.values())
    free = shutil.disk_usage(parent).free
    if free < need:
        raise Abort(f"Zu wenig Platz in {parent}: frei {human(free)}, benötigt höchstens {human(need)}. "
                    "Es wurde nichts geschrieben.")

    created_dir = not target.exists()
    old_umask = os.umask(0o077)
    try:
        target.mkdir(mode=0o700, exist_ok=True)
        os.chmod(target, 0o700)
        files_meta: list[dict] = []
        counts: dict[str, dict] = {}
        try:
            for db in DB_DELETE:
                print(f"  Datenbank {db} ...")
                dest = target / f"db-{db}.dump"
                dump_database(env, db, dest)
                counts[db] = {"tables": table_counts(env, db)}
                files_meta.append(dest)
            for name in BACKUP_FOLDERS:
                print(f"  Ordner {name} ...")
                dest = target / f"folder-{name}.tar.gz"
                tar_folder(env.warm / name, dest, N8N_EXCLUDED if name == "n8n" else ())
                files_meta.append(dest)
            meta = [{"name": p.name, "size": p.stat().st_size, "sha256": sha256_file(p)} for p in files_meta]
            manifest = {"format": 1, "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                        "complete": True, "files": meta, "databases": counts,
                        "n8n_excluded": list(N8N_EXCLUDED)}
            for p in files_meta:
                os.chmod(p, 0o600)
            print("  Prüfung (Prüfsummen, Archive, Probe-Einspielen) ...")
            problems = verify_backup(env, target, manifest, restore_test=True)
            if problems:
                raise Abort("Die Sicherung ist nicht gültig und wurde entfernt:\n  - " + "\n  - ".join(problems))
            (target / SUMS).write_text(sums_text(meta))
            tmp = target / (MANIFEST + ".tmp")
            tmp.write_text(json.dumps(manifest, indent=2))
            os.replace(tmp, target / MANIFEST)  # last: only now the backup counts as present
            for p in (target / SUMS, target / MANIFEST):
                os.chmod(p, 0o600)
        except BaseException:
            for child in target.iterdir():
                child.unlink()
            if created_dir:
                target.rmdir()
            raise
    except OSError as exc:  # e.g. disk full while writing (EC-3)
        raise Abort(f"Schreiben der Sicherung fehlgeschlagen ({exc.__class__.__name__}: {exc.strerror}). "
                    "Die unvollständige Sicherung wurde entfernt.") from None
    finally:
        os.umask(old_umask)
    print(f"Sicherung fertig in {target}:")
    for f in meta:
        print(f"  {f['name']}  {human(f['size'])}  {f['sha256']}")


def verify_command(env: Env, target_arg: str, restore_test: bool) -> None:
    target = Path(os.path.abspath(target_arg))
    manifest = load_manifest(target)
    problems = verify_backup(env, target, manifest, restore_test)
    if problems:
        raise Abort("Sicherung ungültig:\n  - " + "\n  - ".join(problems))
    print(f"Sicherung in {target} ist gültig" + (" (inkl. Probe-Einspielen)." if restore_test else "."))


# ------------------------------------------------------------------ plan / delete
def print_report(area: Area, report: Report) -> None:
    print(f"\n== {area.title} ==")
    if report.empty:
        print("  nichts vorhanden – nichts zu tun")
    for label, count, size in report.items:
        print(f"  {label}: {count}, Größe {size}")
    for u in report.unknown:
        print(f"  UNBEKANNT (wird nie gelöscht): {u}")
    for n in report.notes:
        print(f"  Hinweis: {n}")


def clean(env: Env, areas: list[str], delete: bool, backup_dir: str | None) -> int:
    selected = [ALL_AREAS[a] for a in areas]
    reports = {a.name: a.inspect(env) for a in selected}
    for a in selected:
        print_report(a, reports[a.name])

    # reasons that would stop a deletion; checked for every selected area before the first deletion
    reasons: list[tuple[str, str]] = []
    todo = [a for a in selected if not reports[a.name].empty]
    if any(a.needs_backup for a in todo):
        if not backup_dir:
            reasons.append(("Sicherung", "keine Sicherung angegeben (--backup DIR)"))
        else:
            try:
                verify_command_quiet(env, backup_dir)
            except Abort as exc:
                reasons.append(("Sicherung", str(exc).replace("\n", " ")))
    for a in todo:
        for b in a.blockers(env, reports[a.name]):
            reasons.append((a.title, b))
    if reasons:
        print("\n" + ("Abbruch, es wurde nichts gelöscht:" if delete else "Das Löschen würde abbrechen wegen:"))
        for title, why in reasons:
            print(f"  [{title}] {why}")

    if not delete:
        print("\nProbelauf: es wurde nichts verändert." + (" Zum Löschen: --delete mit --area <Bereich>." if todo else ""))
        return 0
    if reasons:
        return 1
    failed = False
    for a in selected:
        if reports[a.name].empty:
            print(f"\n[{a.title}] nichts zu tun")
            continue
        print(f"\n[{a.title}] lösche ...")
        try:
            for line in a.delete(env, reports[a.name]):
                print(f"  {line}")
        except Abort as exc:
            print(f"  FEHLER: {exc}")
            failed = True
            break
        left = a.inspect(env)
        if left.empty:
            print("  Abschlussprüfung: nichts mehr vorhanden")
        else:
            failed = True
            print("  Abschlussprüfung: noch vorhanden:")
            for label, count, size in left.items:
                print(f"    {label}: {count}")
    return 1 if failed else 0


def verify_command_quiet(env: Env, backup_dir: str) -> None:
    target = Path(os.path.abspath(backup_dir))
    problems = verify_backup(env, target, load_manifest(target), restore_test=False)
    if problems:
        raise Abort("Sicherung ungültig: " + "; ".join(problems))


def main(argv=None, environ=None) -> int:
    ap = argparse.ArgumentParser(description="PROJ-182: Altdaten sichern und löschen (Standard: Probelauf)")
    ap.add_argument("command", nargs="?", choices=("backup", "verify"), help="backup | verify (without: dry run/delete)")
    ap.add_argument("--target", help="backup/verify: Sicherungsordner")
    ap.add_argument("--restore-test", action="store_true", help="verify: Datenbanken in eine leere Datenbank einspielen")
    ap.add_argument("--backup", help="Sicherungsordner, Voraussetzung zum Löschen von Datenbanken und Ordnern")
    ap.add_argument("--area", action="append", choices=AREAS, help="Bereich (mehrfach möglich)")
    ap.add_argument("--delete", action="store_true", help="wirklich löschen (sonst Probelauf)")
    args = ap.parse_args(argv)
    try:
        env = Env(os.environ if environ is None else environ)
        if args.command in ("backup", "verify"):
            if not args.target:
                ap.error("--target DIR fehlt")
            if args.command == "backup":
                backup(env, args.target)
            else:
                verify_command(env, args.target, args.restore_test)
            return 0
        if args.delete and not args.area:
            ap.error("--delete braucht mindestens einen --area <Bereich>")
        areas = list(dict.fromkeys(args.area)) if args.area else list(AREAS)
        return clean(env, areas, args.delete, args.backup)
    except Abort as exc:
        print(f"FEHLER: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Abgebrochen. Ein neuer Lauf macht dort weiter.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
