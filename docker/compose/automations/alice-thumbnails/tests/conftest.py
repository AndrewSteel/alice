"""
Shared fixtures.

- make_pdf(), make_image(): test originals (pages/areas in known colours, EXIF orientation, alpha, CMYK).
- colour(): dominant colour of a region of a rendered thumbnail.
- FakeRegistry: in-memory stand-in for the register interface (claim by registration time, results).
- FakeStore: backlog boundary without PostgreSQL (end-to-end tests use the real one).
"""
from __future__ import annotations

import asyncio
import io
from datetime import datetime, timezone

import pytest
from PIL import Image

from app.config import Settings
from app.registry import RegistryConflict, RegistryUnavailable

RED, GREEN, BLUE, WHITE = (220, 30, 30), (30, 200, 30), (30, 30, 220), (255, 255, 255)
FIRST_START = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)


def make_pdf(path, pages=((RED,), (BLUE,)), password=None):
    """One page per entry; the page is filled with the given colour (None = empty page)."""
    import pymupdf

    doc = pymupdf.open()
    for (fill,) in pages:
        page = doc.new_page(width=595, height=842)
        if fill is not None:
            page.draw_rect(page.rect, color=None, fill=tuple(c / 255 for c in fill))
    kw = {}
    if password:
        kw = {"encryption": pymupdf.PDF_ENCRYPT_AES_256, "user_pw": password, "owner_pw": password}
    doc.save(str(path), **kw)
    return str(path)


def make_image(path, size=(90, 60), fmt=None, *, colours=(RED, GREEN, BLUE), orientation=None, mode="RGB",
               frames=None):
    """Three vertical stripes (left, middle, right) in the given colours."""
    img = Image.new("RGB", size, WHITE)
    w = size[0] // 3
    for i, c in enumerate(colours):
        img.paste(c, (i * w, 0, (i + 1) * w if i < 2 else size[0], size[1]))
    if mode != "RGB":
        img = img.convert(mode)
    kw = {}
    if orientation:
        e = Image.Exif()
        e[0x0112] = orientation
        kw["exif"] = e.tobytes()
    if frames:
        kw["save_all"] = True
        kw["append_images"] = [Image.new("RGB", size, c) for c in frames]
    fmt = fmt or {"jpg": "JPEG", "jpeg": "JPEG", "png": "PNG", "webp": "WEBP", "heic": "HEIF", "tif": "TIFF",
                  "tiff": "TIFF", "gif": "GIF", "bmp": "BMP"}[str(path).rsplit(".", 1)[1].lower()]
    img.save(str(path), fmt, **kw)
    return str(path)


def thumb(data_or_path) -> Image.Image:
    if isinstance(data_or_path, bytes):
        return Image.open(io.BytesIO(data_or_path))
    return Image.open(data_or_path)


def colour(img: Image.Image, box) -> tuple[int, int, int]:
    """Mean colour of a box (x0, y0, x1, y1)."""
    region = img.convert("RGB").crop(box)
    px = list(region.getdata())
    return tuple(sum(p[i] for p in px) // len(px) for i in range(3))


def near(c, ref, tol=50) -> bool:
    return all(abs(a - b) <= tol for a, b in zip(c, ref))


class FakeRegistry:
    """Register interface with sources in memory. `sources[id]` = dict(kind, created, locations, title,
    frontmatter, content, state)."""

    def __init__(self):
        self.sources: dict[str, dict] = {}
        self.calls: list[tuple] = []
        self.down = False
        self.claims: list[dict] = []
        self.conflict_done = False
        self.passwords: list[list] = []
        self.key_problem = False

    async def pdf_passwords(self, sid):
        from app.registry import RegistryKeyProblem

        self.calls.append(("pdf_passwords", sid))
        if self.key_problem:
            raise RegistryKeyProblem("key")
        return [list(p) for p in self.passwords]

    async def pdf_password_used(self, sid, password_id):
        self.calls.append(("used", sid, password_id))

    def add(self, sid, kind="document", path=None, created=None, title=None, content="", frontmatter=None,
            paths=None):
        self.sources[sid] = {
            "kind": kind, "created": created or FIRST_START,
            "locations": [{"path": p, "present": True} for p in (paths or ([path] if path else []))],
            "title": title or sid, "content": content,
            "frontmatter": frontmatter or {"title": title or sid}, "state": "pending", "token": None,
        }
        return sid

    def _check(self):
        if self.down:
            raise RegistryUnavailable("Register nicht erreichbar: ConnectError")

    async def claim(self, stage, limit, *, since=None, before=None):
        self._check()
        self.claims.append({"since": since, "before": before, "limit": limit})
        items = []
        for sid, s in self.sources.items():
            if len(items) >= limit:
                break
            if s["state"] != "pending" or s["kind"] not in ("document", "image", "email"):
                continue
            if since is not None and s["created"] < since:
                continue
            if before is not None and s["created"] >= before:
                continue
            s["state"], s["token"] = "running", f"tok-{sid}"
            items.append({"source_id": sid, "token": s["token"], "kind": s["kind"], "title": s["title"]})
        return {"paused": False, "items": items}

    async def get_source(self, sid):
        self._check()
        s = self.sources[sid]
        return {"id": sid, "kind": s["kind"], "locations": s["locations"]}

    async def read_document(self, sid):
        self._check()
        s = self.sources[sid]
        return {"frontmatter": s["frontmatter"], "content": s["content"]}

    async def done(self, sid, stage, token, skipped=False):
        self.calls.append(("done", sid))
        if self.conflict_done:
            raise RegistryConflict("Stufe ist nicht (mehr) von diesem Worker übernommen")
        self.sources[sid]["state"] = "done"

    async def fail(self, sid, stage, token, error, permanent=False):
        self.calls.append(("fail", sid, error, permanent))
        self.sources[sid]["state"] = "failed_permanent" if permanent else "failed"
        self.sources[sid]["error"] = error

    async def release(self, sid, stage, token, delay_seconds=0):
        self.calls.append(("release", sid, delay_seconds))
        self.sources[sid]["state"] = "released"

    async def heartbeat(self, sid, stage, token):
        self.calls.append(("heartbeat", sid))


class FakeStore:
    def __init__(self, start=FIRST_START):
        self.start = start
        self.down = False

    async def first_start(self):
        if self.down:
            raise ConnectionError("postgres down")
        return self.start


class FakeRenderer:
    """Records jobs; answers with a small JPEG, an exception, or after a delay."""

    def __init__(self):
        self.jobs: list[dict] = []
        self.delay = 0.0
        self.error: Exception | None = None
        self.active = 0
        self.max_active = 0

    async def __call__(self, job):
        self.jobs.append(job)
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        try:
            if self.delay:
                await asyncio.sleep(self.delay)
        finally:
            self.active -= 1
        if self.error:
            raise self.error
        buf = io.BytesIO()
        Image.new("RGB", (400, 400), RED).save(buf, "JPEG")
        return buf.getvalue()


@pytest.fixture
def settings(tmp_path):
    store = tmp_path / "thumbnails"
    store.mkdir()
    return Settings(storage_dir=str(store), poll_seconds=0.01, heartbeat_seconds=3600, registry_grace_seconds=0,
                    nas_root=str(tmp_path / "nas"), nas_retry_seconds=0, timeout_seconds=30)


@pytest.fixture
def nas(tmp_path):
    """A NAS root with one share that holds the test originals."""
    share = tmp_path / "nas" / "docs"
    share.mkdir(parents=True)
    (share / ".keep").write_text("x")
    return share
