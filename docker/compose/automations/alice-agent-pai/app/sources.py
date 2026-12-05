"""Sources of an answer: every archive hit (source_id) and wiki page that a tool delivered."""
from __future__ import annotations

import re

SOURCE_ID = re.compile(r"^[a-z0-9]{12}$")


def collect(value, found: dict | None = None) -> dict:
    found = {} if found is None else found
    if isinstance(value, dict):
        sid = value.get("source_id")
        if isinstance(sid, str) and SOURCE_ID.match(sid):
            found.setdefault(sid, {"id": sid, "title": value.get("title") or ""})
        if value.get("kind") == "wiki_page" and isinstance(value.get("id"), str):
            found.setdefault(value["id"], {"id": value["id"], "title": value.get("title") or ""})
        for v in value.values():
            collect(v, found)
    elif isinstance(value, list):
        for v in value:
            collect(v, found)
    return found


def from_tool_calls(tool_calls: list) -> list[dict]:
    found: dict = {}
    for call in tool_calls:
        collect(call.get("result"), found)
    return list(found.values())
