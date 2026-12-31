#!/usr/bin/env python3
"""PROJ-185: one-time migration of the existing search index to the spelling rule (accents, umlauts, ß).

  scripts/accent-fold-migration.py status                  how far the migration is (objects per collection, state file)
  scripts/accent-fold-migration.py schema                  only add the missing `*_fold` properties (before the services are deployed)
  scripts/accent-fold-migration.py run [--state FILE] [--page N] [--pause S] [--collection C ...]

`run` (1) adds the missing `*_fold` properties to the three chunk collections (schemas/*.json) and (2) fills them
for every existing chunk from the properties it already has (title, sender, city, text ...). It never calls an LLM,
never reads or writes a source markdown and never changes vectors or other properties.

Interruptible and repeatable: chunks are visited in id order, the last id per collection is kept in the state file
(default ./accent-fold-migration.state.json) after every page. A restart continues there; every chunk is changed by
its own id (merge), so nothing is missing or duplicated, even if the same page runs twice. Chunks written by
alice-rag-index meanwhile already carry the properties. Searches keep working all the time (SEARCH_ACCENT_LEGACY=true).
Start again with `--state` on a new file to run through everything once more.

Configuration: WEAVIATE_URL (default http://weaviate:8080), WEAVIATE_API_KEY (optional).
Exit code: 0 done, 1 aborted (rerun to continue), 2 wrong usage.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent))
from accent_fold import fold_props  # noqa: E402  (copy of alice-search-tools/app/fold.py)

COLLECTIONS = {"DocumentChunk": "document-chunk.json", "EmailChunk": "email-chunk.json", "ImageChunk": "image-chunk.json"}
SCHEMAS = Path(__file__).resolve().parent.parent / "schemas"


class Weaviate:
    def __init__(self, url: str, api_key: str | None = None):
        self.url, self.key = url.rstrip("/"), api_key

    def request(self, method: str, path: str, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = Request(self.url + path, data=data, method=method, headers={"Content-Type": "application/json"})
        if self.key:
            req.add_header("Authorization", f"Bearer {self.key}")
        try:
            with urlopen(req, timeout=120) as r:
                raw = r.read()
        except HTTPError as exc:
            raise RuntimeError(f"{method} {path}: HTTP {exc.code} {exc.read()[:300]!r}") from exc
        except URLError as exc:
            raise RuntimeError(f"{method} {path}: {exc.reason}") from exc
        return json.loads(raw) if raw else None


def ensure_properties(w, cls: str) -> list[str]:
    """Add the `*_fold` properties of schemas/<collection>.json that the live collection does not have yet."""
    wanted = [p for p in json.loads((SCHEMAS / COLLECTIONS[cls]).read_text())["properties"] if p["name"].endswith("_fold")]
    have = {p["name"] for p in (w.request("GET", f"/v1/schema/{cls}") or {}).get("properties") or []}
    added = []
    for p in wanted:
        if p["name"] not in have:
            w.request("POST", f"/v1/schema/{cls}/properties", p)
            added.append(p["name"])
    return added


def count(w, cls: str) -> int:
    q = "{ Aggregate { %s { meta { count } } } }" % cls
    rows = ((w.request("POST", "/v1/graphql", {"query": q}) or {}).get("data") or {}).get("Aggregate", {}).get(cls) or []
    return int((rows[0].get("meta") or {}).get("count") or 0) if rows else 0


def migrate(w, cls: str, state: dict, save, page: int = 100, pause: float = 0.0, log=print) -> int:
    """Fill the `_fold` properties of every chunk after the saved cursor. Returns the number of changed chunks."""
    changed = seen = 0
    after = state.get(cls, "")
    while True:
        path = f"/v1/objects?class={cls}&limit={page}" + (f"&after={after}" if after else "")
        objs = (w.request("GET", path) or {}).get("objects") or []
        if not objs:
            break
        for o in objs:
            props = o.get("properties") or {}
            want = fold_props(props)
            if any(props.get(k) != v for k, v in want.items()):
                w.request("PATCH", f"/v1/objects/{cls}/{o['id']}", {"class": cls, "properties": want})
                changed += 1
        seen += len(objs)
        after = objs[-1]["id"]
        state[cls] = after
        save()
        log(f"  {cls}: {seen} checked, {changed} changed")
        if pause:
            time.sleep(pause)
    state[cls + ":done"] = True
    save()
    return changed


def load_state(path: Path) -> dict:
    return json.loads(path.read_text()) if path.exists() else {}


def main(argv=None, w=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("command", choices=["status", "schema", "run"])
    ap.add_argument("--state", default="accent-fold-migration.state.json")
    ap.add_argument("--page", type=int, default=100)
    ap.add_argument("--pause", type=float, default=0.0, help="seconds between pages (relieves Weaviate)")
    ap.add_argument("--collection", action="append", choices=list(COLLECTIONS))
    args = ap.parse_args(argv)
    w = w or Weaviate(os.environ.get("WEAVIATE_URL", "http://weaviate:8080"), os.environ.get("WEAVIATE_API_KEY"))
    state_path = Path(args.state)
    state = load_state(state_path)
    save = lambda: state_path.write_text(json.dumps(state, indent=1))  # noqa: E731
    try:
        for cls in args.collection or list(COLLECTIONS):
            if args.command == "status":
                print(f"{cls}: {count(w, cls)} chunks, {'done' if state.get(cls + ':done') else 'cursor ' + (state.get(cls) or 'at start')}")
                continue
            added = ensure_properties(w, cls)
            print(f"{cls}: properties added: {', '.join(added) or 'none'}; {count(w, cls)} chunks")
            if args.command == "schema":
                continue
            changed = migrate(w, cls, state, save, args.page, args.pause)
            print(f"{cls}: done, {changed} chunks changed, {count(w, cls)} chunks in total")
    except RuntimeError as exc:
        print(f"Aborted: {exc}\nRun the same command again to continue.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
