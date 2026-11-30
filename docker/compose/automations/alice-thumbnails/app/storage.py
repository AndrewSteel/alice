"""Storage folder of the thumbnails: one `<id>.jpg` per source, written atomically (AK-19, AK-28).

Temporary files start with a dot and end with `.tmp`; they never count as thumbnails. The folder is never
created by the service: a missing mount must show up as unhealthy, not as a silently empty folder.
"""
from __future__ import annotations

import os
import re
import secrets
import time

ID = re.compile(r"^[a-z0-9]{12}$")


class Storage:
    def __init__(self, root: str):
        self.root = root

    def path(self, source_id: str) -> str:
        if not ID.match(source_id):
            raise ValueError("invalid source id")
        return os.path.join(self.root, f"{source_id}.jpg")

    def probe(self) -> str | None:
        """None if the folder exists and is writable, else the reason (EC-10, AK-36)."""
        if not os.path.isdir(self.root):
            return "Ablageordner fehlt"
        tmp = os.path.join(self.root, f".probe-{secrets.token_hex(6)}.tmp")
        try:
            with open(tmp, "wb") as f:
                f.write(b"ok")
            os.unlink(tmp)
        except OSError as exc:
            return f"Ablageordner nicht beschreibbar ({exc.strerror or exc.__class__.__name__})"
        return None

    def put(self, source_id: str, data: bytes) -> None:
        """Write to a temporary file, fsync, then replace `<id>.jpg` in one step."""
        final = self.path(source_id)
        tmp = os.path.join(self.root, f".{source_id}.{secrets.token_hex(6)}.tmp")
        try:
            with open(tmp, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, final)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def files(self) -> list[str]:
        """All file names in the folder except temporary files (for the reconciliation, PROJ-120 level 8)."""
        with os.scandir(self.root) as it:
            return sorted(e.name for e in it if not e.name.startswith(".") and e.is_file(follow_symlinks=False))

    def count(self) -> int:
        with os.scandir(self.root) as it:
            return sum(1 for e in it if e.name.endswith(".jpg") and not e.name.startswith("."))

    def cleanup(self, max_age_seconds: float) -> int:
        """Remove temporary files older than `max_age_seconds` (left behind by a crash)."""
        n = 0
        now = time.time()
        with os.scandir(self.root) as it:
            for e in it:
                if e.name.startswith(".") and e.name.endswith(".tmp"):
                    try:
                        if now - e.stat(follow_symlinks=False).st_mtime > max_age_seconds:
                            os.unlink(e.path)
                            n += 1
                    except OSError:
                        pass
        return n
