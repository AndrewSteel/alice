#!/usr/bin/env bash
# Container smoke test (scripts/test-containers.sh), inside the running image against the throwaway PostgreSQL:
# /health; 401 without / with a forged token; 403 for haushalt writes; create against a tiny in-container IMAP
# server (success, wrong password -> 422, nothing saved), list per role, change, delete.
set -euo pipefail
docker exec -i "$CT_CONTAINER" python - <<'PY'
import asyncio, json, os, socketserver, threading, time, urllib.error, urllib.request

import asyncpg, jwt

BASE = "http://localhost:8027"
ADMIN, HOUSE = "a1400000-0000-0000-0000-00000000c001", "a1400000-0000-0000-0000-00000000c002"
private = open("/run/secrets/jwt_private.pem").read()


class Handler(socketserver.StreamRequestHandler):  # greeting, CAPABILITY, LOGIN (password "secret"), LOGOUT
    def handle(self):
        self.wfile.write(b"* OK ready\r\n")
        for line in self.rfile:
            tag, _, rest = line.decode().rstrip("\r\n").partition(" ")
            cmd = rest.split(" ")[0].upper()
            if cmd == "CAPABILITY":
                self.wfile.write(f"* CAPABILITY IMAP4rev1\r\n{tag} OK done\r\n".encode())
            elif cmd == "LOGIN":
                ok = rest.endswith(' "secret"')
                self.wfile.write(f"{tag} {'OK fine' if ok else 'NO bad'}\r\n".encode())
            elif cmd == "LOGOUT":
                self.wfile.write(f"* BYE\r\n{tag} OK done\r\n".encode())
                return
            else:
                self.wfile.write(f"{tag} OK done\r\n".encode())


srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
srv.daemon_threads = True
threading.Thread(target=srv.serve_forever, daemon=True).start()
PORT = srv.server_address[1]


def call(method, path, body=None, token=None):
    req = urllib.request.Request(BASE + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def token(uid, role):
    return jwt.encode({"user_id": uid, "role": role, "exp": int(time.time()) + 300}, private, algorithm="RS256")


async def db(sql, *args):
    con = await asyncpg.connect(os.environ["POSTGRES_DSN"])
    try:
        return await con.fetch(sql, *args)
    finally:
        await con.close()


for uid, name, role in ((ADMIN, "smoke140-a", "admin"), (HOUSE, "smoke140-h", "haushalt")):
    asyncio.run(db("INSERT INTO alice.users (id, username, role, is_active) VALUES ($1::uuid, $2, $3, TRUE) "
                   "ON CONFLICT (id) DO NOTHING", uid, name, role))
try:
    a, h = token(ADMIN, "admin"), token(HOUSE, "haushalt")
    box = {"display_name": "Smoke", "imap_host": "127.0.0.1", "imap_port": PORT, "imap_username": "u@example.invalid",
           "password": "secret", "ssl_enabled": False}
    assert call("GET", "/health")[0] == 200
    assert call("GET", "/mailboxes")[0] == 401
    assert call("GET", "/mailboxes", token=a[:-4] + "AAAA")[0] == 401
    assert call("POST", "/mailboxes", box, h) == (403, b'{"error":"forbidden"}')
    assert call("GET", "/mailboxes", token=a) == (200, b'{"mailboxes":[]}')
    assert call("POST", "/mailboxes", {**box, "imap_port": 0}, a) == (400, b'{"error":"invalid_port"}')
    assert call("POST", "/mailboxes", {**box, "password": "wrong"}, a) == (422, b'{"error":"login_rejected"}')
    assert call("GET", "/mailboxes", token=a) == (200, b'{"mailboxes":[]}')
    status, body = call("POST", "/mailboxes", box, a)
    assert status == 201, (status, body)
    mb = json.loads(body)
    assert mb["status"] == "active" and "password" not in body.decode()
    assert call("POST", "/mailboxes", box, a) == (409, b'{"error":"mailbox_exists"}')
    status, body = call("GET", "/mailboxes", token=h)
    assert status == 200 and set(json.loads(body)["mailboxes"][0]) == {"id", "display_name", "status", "last_error", "mails_indexed", "last_synced_at"}
    status, body = call("PUT", "/mailboxes", {"id": mb["id"], "display_name": "Neu"}, a)
    assert status == 200 and json.loads(body)["display_name"] == "Neu"
    assert call("PUT", "/mailboxes", {"id": mb["id"], "password": "wrong"}, a) == (422, b'{"error":"login_rejected"}')
    assert call("DELETE", "/mailboxes?id=" + mb["id"], token=a)[0] == 204
    assert call("DELETE", "/mailboxes?id=" + mb["id"], token=a) == (404, b'{"error":"mailbox_not_found"}')
    print("alice-mailbox-api smoke OK")
finally:
    asyncio.run(db("DELETE FROM alice.users WHERE id = ANY($1::uuid[])", [ADMIN, HOUSE]))
PY
