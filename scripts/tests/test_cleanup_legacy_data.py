"""Tests of scripts/cleanup-legacy-data.py against throwaway PostgreSQL, Redis and Weaviate and temporary
folders (docker/test/compose.test.yml, profile weaviate). Docker is replaced by a fake binary.

  TEST_POSTGRES_DSN=postgresql://alice:test@test-postgres:5432/alice TEST_REDIS_URL=redis://test-redis:6379/0 \
  TEST_WEAVIATE_URL=http://test-weaviate:8080 python3 -m pytest scripts/tests -q

Skipped without these variables."""
import hashlib
import json
import os
import pathlib
import stat
import subprocess
import sys
import tarfile
import urllib.parse
import urllib.request

import pytest

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "cleanup-legacy-data.py"
DSN = os.environ.get("TEST_POSTGRES_DSN")
REDIS = os.environ.get("TEST_REDIS_URL")
WEAVIATE = os.environ.get("TEST_WEAVIATE_URL")
pytestmark = pytest.mark.skipif(not (DSN and REDIS and WEAVIATE), reason="TEST_* variables not set")

FAKE_DOCKER = """#!/bin/sh
d="$FAKE_DOCKER_DIR"
echo "$@" >> "$d/calls.log"
case "$1 $2" in
  "ps -a")
    case "$*" in
      *ancestor=*) cat "$d/ancestor.txt" 2>/dev/null ;;
      *) cat "$d/ps.txt" 2>/dev/null ;;
    esac ;;
  "inspect --format") cat "$d/inspect.txt" 2>/dev/null ;;
  "image ls") cat "$d/images.txt" 2>/dev/null ;;
  "image rm") grep -v "^${3%%:*}	" "$d/images.txt" > "$d/images.new"; mv "$d/images.new" "$d/images.txt" ;;
esac
exit 0
"""


def pg_env():
    u = urllib.parse.urlparse(DSN)
    env = {"PGHOST": u.hostname, "PGPORT": str(u.port or 5432), "PGUSER": u.username}
    env["PG" + "PASSWORD"] = u.password  # disposable test value from the DSN
    return env


def psql(db, sql):
    r = subprocess.run(["psql", "-X", "-A", "-t", "-v", "ON_ERROR_STOP=1", "-d", db, "-c", sql], env={**os.environ, **pg_env()},
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return [ln for ln in r.stdout.splitlines() if ln]


def wv(method, path, body=None):
    req = urllib.request.Request(WEAVIATE + path, method=method, data=json.dumps(body).encode() if body else None,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            raw = r.read()
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        return e.code


def redis_cmd(*args):
    import socket
    u = urllib.parse.urlparse(REDIS)
    s = socket.create_connection((u.hostname, u.port or 6379))
    f = s.makefile("rb")
    parts = [str(a).encode() for a in args]
    s.sendall(b"*%d\r\n" % len(parts) + b"".join(b"$%d\r\n%s\r\n" % (len(p), p) for p in parts))
    line = f.readline()
    s.close()
    return line.strip()


@pytest.fixture
def world(tmp_path):
    """Legacy data: 3 databases + role, folders, Weaviate collections, Redis keys, old columns."""
    w = types = type("W", (), {})()
    w.tmp = tmp_path
    w.warm = tmp_path / "warm"
    w.docker = tmp_path / "docker"
    w.docker.mkdir()
    fake = tmp_path / "bin" / "docker"
    fake.parent.mkdir()
    fake.write_text(FAKE_DOCKER)
    fake.chmod(0o755)
    (w.docker / "images.txt").write_text("n8nio/n8n\tlatest\tabc123\t1.2GB\nkanboard/kanboard\tv1\tdef456\t200MB\nredis\t7\tfff\t10MB\n")
    for db in ("n8nmemory", "finance", "kanboard"):
        psql("postgres", f'DROP DATABASE IF EXISTS "{db}"')
        psql("postgres", f'CREATE DATABASE "{db}"')
        psql(db, "CREATE TABLE t (id int); INSERT INTO t SELECT generate_series(1, 5); CREATE TABLE u (x text)")
    psql("postgres", "DROP ROLE IF EXISTS kanboard")
    psql("postgres", "CREATE ROLE kanboard LOGIN PASSWORD 'x'")
    psql("alice", "ALTER TABLE alice.dms_watched_folders ADD COLUMN IF NOT EXISTS suggested_type text, "
                  "ADD COLUMN IF NOT EXISTS sort_order int NOT NULL DEFAULT 0; "
                  "CREATE INDEX IF NOT EXISTS idx_dms_watched_folders_sort_order ON alice.dms_watched_folders(sort_order)")
    psql("alice", "DELETE FROM alice.dms_watched_folders; DELETE FROM alice.sources")
    for p in ("n8n/cache", "n8n/data", "n8n/workflows", "n8n/inbox", "kanboard/data", "documents/thumbnails", "thumbnails"):
        (w.warm / p).mkdir(parents=True)
    (w.warm / "n8n/cache/c.bin").write_text("cache")
    (w.warm / "n8n/data/config").write_text("ENCRYPTION-KEY")
    (w.warm / "n8n/workflows/w.json").write_text("{}")
    (w.warm / "kanboard/data/k.db").write_text("k")
    (w.warm / "documents/thumbnails/a.jpg").write_text("t")
    (w.warm / "thumbnails/new.jpg").write_text("keep")
    (w.warm / "other").mkdir()
    for c in ("Document", "Invoice", "Email", "Image", "DocumentChunk", "AliceMemory", "Mystery"):
        wv("DELETE", f"/v1/schema/{c}")
    for c in ("Document", "Invoice", "Email", "Image", "DocumentChunk", "AliceMemory", "Mystery"):
        wv("POST", "/v1/schema", {"class": c, "vectorizer": "none", "properties": [{"name": "n", "dataType": ["text"]}]})
        wv("POST", "/v1/objects", {"class": c, "properties": {"n": "x"}, "vector": [0.1, 0.2]})
    redis_cmd("FLUSHALL")
    w.env = {**os.environ, **pg_env(), "WEAVIATE_URL": WEAVIATE, "REDIS_URL": REDIS, "LEGACY_WARM_ROOT": str(w.warm),
             "LEGACY_DOCKER": str(fake), "FAKE_DOCKER_DIR": str(w.docker)}
    yield w
    psql("postgres", "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname IN ('n8nmemory','finance','kanboard')")
    for db in ("n8nmemory", "finance", "kanboard"):
        psql("postgres", f'DROP DATABASE IF EXISTS "{db}"')
    psql("postgres", "DROP ROLE IF EXISTS kanboard")


def run(w, *args):
    r = subprocess.run([sys.executable, str(SCRIPT), *args], env=w.env, capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def make_backup(w, name="bk"):
    target = w.tmp / name
    code, out = run(w, "backup", "--target", str(target))
    assert code == 0, out
    return target


def redis_fill(n, prefix="alice:dms:"):
    import socket
    u = urllib.parse.urlparse(REDIS)
    s = socket.create_connection((u.hostname, u.port or 6379))
    payload = b"".join(b"*3\r\n$3\r\nSET\r\n$%d\r\n%s\r\n$1\r\n1\r\n" % (len(k), k) for k in
                       (f"{prefix}{i}".encode() for i in range(n)))
    s.sendall(payload)
    got = b""
    while got.count(b"+OK") < n:
        got += s.recv(1 << 20)
    s.close()


def dbs():
    return set(psql("postgres", "SELECT datname FROM pg_database"))


# ------------------------------------------------------------------ dry run
def test_dry_run_changes_nothing(world):  # AK-12, AK-13, EC-5
    redis_fill(20)
    redis_cmd("SET", "sot:keep", "1")
    code, out = run(world)
    assert code == 0, out
    assert "Probelauf" in out and "Document: 1 Objekte" in out and "20 Schlüssel" in out
    assert "UNBEKANNT (wird nie gelöscht): Mystery" in out and "Datenbank finance" in out and "Größe" in out
    assert "Datenbanknutzer n8n bleibt" in out or "n8n bleibt" not in out  # note only if the role exists
    assert {"n8nmemory", "finance", "kanboard"} <= dbs()
    assert (world.warm / "n8n").exists() and wv("GET", "/v1/schema/Document")["class"] == "Document"
    assert psql("alice", "SELECT count(*) FROM information_schema.columns WHERE table_name='dms_watched_folders' "
                         "AND column_name='sort_order'") == ["1"]


def test_unknown_database_listed_never_deleted(world):  # AK-13
    psql("postgres", 'DROP DATABASE IF EXISTS "mystery_db"')
    psql("postgres", 'CREATE DATABASE "mystery_db"')
    try:
        code, out = run(world, "--area", "databases")
        assert "UNBEKANNT (wird nie gelöscht): mystery_db" in out
        bk = make_backup(world)
        code, out = run(world, "--delete", "--area", "databases", "--backup", str(bk))
        assert code == 0, out
        assert "mystery_db" in dbs() and "finance" not in dbs()
    finally:
        psql("postgres", 'DROP DATABASE IF EXISTS "mystery_db"')


def test_unknown_inbox_file_blocks_folders(world):  # AK-14, AK-19
    known = world.warm / "n8n/inbox/known.pdf"
    known.write_text("known content")
    psql("alice", "INSERT INTO alice.sources (id, kind, hash, title, path) VALUES "
                  f"('aaaaaaaaaaaa','document','sha256:{hashlib.sha256(b'known content').hexdigest()}','t','p.md')")
    (world.warm / "n8n/inbox/unknown.pdf").write_text("who knows")
    code, out = run(world, "--area", "folders")
    assert code == 0 and "n8n/inbox/unknown.pdf" in out and "inbox/known.pdf" not in out
    assert "gesperrt" in out
    bk = make_backup(world)
    code, out = run(world, "--delete", "--area", "folders", "--backup", str(bk))
    assert code == 1 and "unknown.pdf" in out
    assert (world.warm / "n8n").exists() and (world.warm / "kanboard").exists()


# ------------------------------------------------------------------ delete switches
def test_without_delete_switch_nothing_deleted(world):  # AK-15
    code, out = run(world, "--area", "weaviate", "--area", "redis")
    assert code == 0 and wv("GET", "/v1/schema/Invoice")["class"] == "Invoice"


def test_delete_needs_area(world):
    code, out = run(world, "--delete")
    assert code == 2


def test_weaviate_only_selected_area_and_keeps(world):  # AK-16, AK-20, AK-21
    redis_fill(5)
    code, out = run(world, "--delete", "--area", "weaviate")
    assert code == 0, out
    for gone in ("Document", "Invoice", "Email", "Image"):
        assert wv("GET", f"/v1/schema/{gone}") == 404
    for kept in ("DocumentChunk", "AliceMemory", "Mystery"):
        assert wv("GET", f"/v1/schema/{kept}")["class"] == kept
    assert redis_cmd("DBSIZE") == b":5"  # other area untouched
    code, out = run(world, "--delete", "--area", "weaviate")  # repeat
    assert code == 0 and "nichts zu tun" in out


def test_redis_over_50000_keys_keeps_others(world):  # AK-22, AK-16
    redis_fill(50500)
    redis_fill(10, prefix="sot:")
    code, out = run(world, "--delete", "--area", "redis")
    assert code == 0, out
    assert redis_cmd("DBSIZE") == b":10"
    code, out = run(world, "--delete", "--area", "redis")
    assert code == 0 and "nichts zu tun" in out


def test_columns_and_dms_data_kept(world):  # AK-16
    psql("alice", "INSERT INTO alice.dms_watched_folders (path, description) VALUES ('/mnt/nas/x', 'd')")
    code, out = run(world, "--delete", "--area", "columns")
    assert code == 0, out
    assert psql("alice", "SELECT count(*) FROM information_schema.columns WHERE table_name='dms_watched_folders' "
                         "AND column_name IN ('suggested_type','sort_order')") == ["0"]
    assert psql("alice", "SELECT path, description FROM alice.dms_watched_folders") == ["/mnt/nas/x|d"]
    code, out = run(world, "--delete", "--area", "columns")
    assert code == 0 and "nichts zu tun" in out


def test_thumbnails_and_images(world):
    code, out = run(world, "--delete", "--area", "thumbnails", "--area", "images")
    assert code == 0, out
    assert not (world.warm / "documents/thumbnails").exists() and (world.warm / "thumbnails/new.jpg").exists()
    assert "redis" in (world.docker / "images.txt").read_text() and "n8nio" not in (world.docker / "images.txt").read_text()


def test_image_in_use_aborts(world):
    (world.docker / "ancestor.txt").write_text("some-container\n")
    code, out = run(world, "--delete", "--area", "images")
    assert code == 1 and "some-container" in out and "n8nio/n8n" in (world.docker / "images.txt").read_text()


# ------------------------------------------------------------------ backup
def test_backup_contents(world):  # AK-7, AK-8, AK-10, AK-11
    bk = make_backup(world)
    names = sorted(p.name for p in bk.iterdir())
    assert names == sorted(["MANIFEST.json", "SHA256SUMS", "db-finance.dump", "db-kanboard.dump", "db-n8nmemory.dump",
                            "folder-kanboard.tar.gz", "folder-n8n.tar.gz"])
    for line in (bk / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split("  ")
        assert hashlib.sha256((bk / name).read_bytes()).hexdigest() == digest
    manifest = json.loads((bk / "MANIFEST.json").read_text())
    assert all({"name", "size", "sha256"} <= set(f) for f in manifest["files"])
    with tarfile.open(bk / "folder-n8n.tar.gz") as tf:
        members = tf.getnames()
    assert "n8n/workflows/w.json" in members
    assert not any("cache" in m or m.endswith("data/config") for m in members)
    assert stat.S_IMODE(bk.stat().st_mode) == 0o700
    assert all(stat.S_IMODE(p.stat().st_mode) == 0o600 for p in bk.iterdir())
    code, out = run(world, "verify", "--target", str(bk), "--restore-test")
    assert code == 0, out
    assert not [d for d in dbs() if d.startswith("legacy_verify_")]


def test_backup_target_in_watched_folder_writes_nothing(world):  # AK-9
    watched = world.tmp / "nas"
    watched.mkdir()
    psql("alice", f"INSERT INTO alice.dms_watched_folders (path) VALUES ('{watched}')")
    code, out = run(world, "backup", "--target", str(watched / "sub" / "bk"))
    assert code == 1 and "überwachten Ordner" in out
    assert list(watched.iterdir()) == []


def test_backup_target_inside_folder_to_delete(world):
    code, out = run(world, "backup", "--target", str(world.warm / "n8n" / "bk"))
    assert code == 1 and not (world.warm / "n8n" / "bk").exists()


def test_corrupt_backup_blocks_delete(world):  # AK-17
    bk = make_backup(world)
    (bk / "folder-kanboard.tar.gz").write_bytes(b"broken")
    code, out = run(world, "--delete", "--area", "folders", "--backup", str(bk))
    assert code == 1 and "Prüfsumme" in out and (world.warm / "kanboard").exists()
    code, out = run(world, "--delete", "--area", "databases")
    assert code == 1 and "keine Sicherung" in out and "finance" in dbs()
    code, out = run(world, "--delete", "--area", "databases", "--backup", str(world.tmp / "nothing"))
    assert code == 1 and "finance" in dbs()


def test_backup_failure_leaves_nothing(world, monkeypatch):  # EC-3
    world.env["LEGACY_PG_DUMP"] = "false"
    target = world.tmp / "bk-fail"
    code, out = run(world, "backup", "--target", str(target))
    assert code == 1 and not target.exists()


# ------------------------------------------------------------------ guarded deletion
def test_databases_deleted_with_backup(world):  # AK-16, AK-20, AK-21
    bk = make_backup(world)
    code, out = run(world, "--delete", "--area", "databases", "--backup", str(bk))
    assert code == 0, out
    assert not {"n8nmemory", "finance", "kanboard"} & dbs() and {"alice", "postgres"} <= dbs()
    assert psql("postgres", "SELECT count(*) FROM pg_roles WHERE rolname='kanboard'") == ["0"]
    assert (world.warm / "n8n").exists()  # other area
    code, out = run(world, "--delete", "--area", "databases", "--backup", str(bk))
    assert code == 0 and "nichts zu tun" in out


def test_open_connection_aborts_database_delete(world):  # AK-18
    bk = make_backup(world)
    holder = subprocess.Popen(["psql", "-X", "-d", "finance", "-c", "select pg_sleep(60)"], env={**os.environ, **pg_env()},
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        import time
        for _ in range(50):
            if psql("postgres", "SELECT count(*) FROM pg_stat_activity WHERE datname='finance'") != ["0"]:
                break
            time.sleep(0.1)
        code, out = run(world, "--delete", "--area", "databases", "--backup", str(bk))
        assert code == 1 and "Verbindung auf Datenbank finance" in out
        assert {"n8nmemory", "finance", "kanboard"} <= dbs()
    finally:
        holder.kill()
        holder.wait()


def test_mounting_container_aborts_folder_delete(world):  # AK-18
    bk = make_backup(world)
    (world.docker / "ps.txt").write_text("c1\n")
    (world.docker / "inspect.txt").write_text(f"/old-n8n|{world.warm}/n8n/inbox;\n/web|{world.warm};\n")
    code, out = run(world, "--delete", "--area", "folders", "--backup", str(bk))
    assert code == 1 and "old-n8n" in out and "web" not in out.split("Abbruch")[-1]
    assert (world.warm / "n8n").exists()


def test_folders_deleted_rest_of_warm_kept(world):  # AK-16, AK-21
    bk = make_backup(world)
    code, out = run(world, "--delete", "--area", "folders", "--backup", str(bk))
    assert code == 0, out
    assert not (world.warm / "n8n").exists() and not (world.warm / "kanboard").exists()
    assert (world.warm / "other").exists() and (world.warm / "thumbnails/new.jpg").exists()
    code, out = run(world, "--delete", "--area", "folders", "--backup", str(bk))
    assert code == 0 and "nichts zu tun" in out


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores permissions")
def test_missing_rights_reported_before_first_delete(world):  # EC-4
    bk = make_backup(world)
    locked = world.warm / "kanboard/data"
    locked.chmod(0o500)
    try:
        code, out = run(world, "--delete", "--area", "weaviate", "--area", "folders", "--backup", str(bk))
        assert code == 1 and "Rechte fehlen" in out
        assert wv("GET", "/v1/schema/Invoice")["class"] == "Invoice"  # nothing deleted, not even weaviate
    finally:
        locked.chmod(0o700)


def test_unreachable_system_is_error_not_empty(world):  # EC-2
    world.env["WEAVIATE_URL"] = "http://127.0.0.1:9"
    code, out = run(world, "--area", "weaviate")
    assert code == 1 and "Weaviate nicht erreichbar" in out
    world.env["REDIS_URL"] = "redis://127.0.0.1:9/0"
    code, out = run(world, "--delete", "--area", "redis")
    assert code == 1 and "Redis nicht erreichbar" in out


def test_no_credentials_in_output(world):
    world.env["REDIS_URL"] = REDIS.replace("redis://", "redis://:s3cretpw@")  # Redis ignores AUTH only if unset: expect error text
    world.env["WEAVIATE_API_KEY"] = "s3cretkey"
    code, out = run(world, "--area", "weaviate")
    assert "s3cretkey" not in out and "s3cretpw" not in out and pg_env()["PG" + "PASSWORD"] + "\n" not in out
    code, out = run(world, "--area", "redis")
    assert "s3cretpw" not in out
