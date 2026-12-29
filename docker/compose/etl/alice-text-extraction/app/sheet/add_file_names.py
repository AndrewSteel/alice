"""One-time run after the deploy (PROJ-181): sheets rewritten before the `- Dateiname:` lines existed get them.

No call to the model, nothing is read from the NAS. Repeatable: a document that has the lines is left alone.

  docker exec alice-text-extraction python -m app.sheet.add_file_names          count only
  docker exec alice-text-extraction python -m app.sheet.add_file_names --write
"""
from __future__ import annotations

import asyncio
import sys

from ..config import Settings
from ..registry import RegistryClient, RegistryConflict, RegistryError
from ..text import detect_language
from .content import with_file_names
from .store import Store


async def add_file_names(settings, store: Store, registry: RegistryClient, write: bool) -> dict:
    out = {"changed": 0, "unchanged": 0, "failed": []}
    for row in await store.sheets():
        if row["excluded"] or not row["rewritten_at"]:
            continue
        sid = row["source_id"]
        try:
            d = await registry.read_document(sid)
            content = with_file_names(d["content"])
            changed = content != d["content"] and "content" not in (d["frontmatter"].get("manual") or [])
            if changed and write:
                await registry.write(sid, fields={"language": detect_language(content, settings.language_min_chars)},
                                     content=content, batch=True)
        except (RegistryConflict, RegistryError) as exc:  # locked or missing markdown: skip this one
            out["failed"].append(f"{sid} ({exc.__class__.__name__})")
            continue
        out["changed" if changed else "unchanged"] += 1
    return out


async def main() -> None:
    import asyncpg

    settings = Settings.from_env()
    registry = RegistryClient(settings.registry_url, settings.registry_timeout_seconds)
    async with asyncpg.create_pool(dsn=settings.postgres_dsn, min_size=1, max_size=1) as pool:
        print(await add_file_names(settings, Store(pool), registry, "--write" in sys.argv[1:]))
    await registry.close()


if __name__ == "__main__":
    asyncio.run(main())
