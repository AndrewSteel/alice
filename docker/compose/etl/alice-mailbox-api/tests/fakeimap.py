"""Minimal IMAP test server (plain TCP): greeting, CAPABILITY, LOGIN, LOGOUT. No real mail data."""
from __future__ import annotations

import re
import socketserver
import threading


class FakeImap:
    def __init__(self, username="user@example.invalid", password="secret", hang=False):
        self.username, self.password, self.hang = username, password, hang
        self.logins = 0
        self.commands: list[str] = []
        me = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                if me.hang:
                    threading.Event().wait(30)  # accepts the connection, never greets
                    return
                w = self.wfile
                w.write(b"* OK fake IMAP ready\r\n")
                while True:
                    line = self.rfile.readline()
                    if not line:
                        return
                    tag, _, rest = line.decode("utf-8", "replace").rstrip("\r\n").partition(" ")
                    cmd = rest.split(" ")[0].upper()
                    me.commands.append(cmd)
                    if cmd == "LOGIN":
                        me.logins += 1
                        toks = [t[1:-1].replace('\\"', '"').replace("\\\\", "\\") if t.startswith('"') else t
                                for t in re.findall(r'"(?:[^"\\]|\\.)*"|\S+', rest)[1:]]
                        ok = toks == [me.username, me.password]
                        w.write(f"{tag} {'OK logged in' if ok else 'NO [AUTHENTICATIONFAILED] bad'}\r\n".encode())
                    elif cmd == "LOGOUT":
                        w.write(f"* BYE\r\n{tag} OK bye\r\n".encode())
                        return
                    elif cmd == "CAPABILITY":
                        w.write(f"* CAPABILITY IMAP4rev1\r\n{tag} OK done\r\n".encode())
                    else:
                        w.write(f"{tag} OK\r\n".encode())

        class TCP(socketserver.ThreadingTCPServer):
            daemon_threads = True
            allow_reuse_address = True

        self.tcp = TCP(("127.0.0.1", 0), Handler)
        self.port = self.tcp.server_address[1]
        threading.Thread(target=self.tcp.serve_forever, daemon=True).start()

    def close(self):
        self.tcp.shutdown()
        self.tcp.server_close()
