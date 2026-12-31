"""PROJ-185: scripts/accent-fold-migration.py against an in-memory Weaviate (no network, no LLM).

  python3 -m pytest scripts/tests/test_accent_fold_migration.py -q"""
import importlib.util
import json
import pathlib

import pytest

SCRIPTS = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("accent_fold_migration", SCRIPTS / "accent-fold-migration.py")
mig = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mig)


class FakeWeaviate:
    def __init__(self, n=7, fail_after=None):
        self.objects = {}
        for i in range(n):
            oid = f"00000000-0000-0000-0000-{i:012d}"
            self.objects[oid] = {"id": oid, "properties": {"text": f"Müller {i}", "city": "Mogán", "tags": ["Café"]}}
        self.schema = {"properties": [{"name": "text"}, {"name": "city"}]}
        self.patches = 0
        self.fail_after = fail_after
        self.calls = []

    def request(self, method, path, body=None):
        self.calls.append((method, path))
        if path.startswith("/v1/schema") and method == "GET":
            return self.schema
        if path.startswith("/v1/schema") and method == "POST":
            self.schema["properties"].append(body)
            return body
        if path == "/v1/graphql":
            return {"data": {"Aggregate": {"ImageChunk": [{"meta": {"count": len(self.objects)}}]}}}
        if method == "GET":
            q = dict(p.split("=") for p in path.split("?")[1].split("&"))
            ids = sorted(i for i in self.objects if i > q.get("after", ""))[: int(q["limit"])]
            return {"objects": [json.loads(json.dumps(self.objects[i])) for i in ids]}
        if method == "PATCH":
            if self.fail_after is not None and self.patches >= self.fail_after:
                raise RuntimeError("Weaviate went away")
            self.patches += 1
            self.objects[path.rsplit("/", 1)[1]]["properties"].update(body["properties"])
            return None
        raise AssertionError(path)


def run(w, state, *extra):
    return mig.main(["run", "--collection", "ImageChunk", "--state", str(state), "--page", "3", *extra], w)


def test_fills_fold_properties_and_keeps_the_rest(tmp_path):
    w = FakeWeaviate()
    assert run(w, tmp_path / "s.json") == 0
    assert len(w.objects) == 7
    for o in w.objects.values():
        p = o["properties"]
        assert p["city_fold"] == "mogan" and p["tags_fold"] == ["cafe"] and p["text_fold"].startswith("muller")
        assert p["city"] == "Mogán" and p["text"].startswith("Müller")          # originals untouched
    assert {"text_fold", "city_fold"} <= {p["name"] for p in w.schema["properties"]}


def test_interrupted_run_continues_without_gaps_or_duplicates(tmp_path):
    state = tmp_path / "s.json"
    w = FakeWeaviate(fail_after=4)
    assert run(w, state) == 1                      # aborted in the middle
    assert 0 < w.patches < 7
    w.fail_after = None
    assert run(w, state) == 0
    assert len(w.objects) == 7 and all("text_fold" in o["properties"] for o in w.objects.values())
    patched = w.patches
    assert run(w, tmp_path / "again.json") == 0    # a full second run changes nothing
    assert w.patches == patched


def test_resume_does_not_revisit_finished_pages(tmp_path):
    state = tmp_path / "s.json"
    w = FakeWeaviate(fail_after=4)
    run(w, state)
    saved = json.loads(state.read_text())["ImageChunk"]
    w.fail_after = None
    w.calls.clear()
    run(w, state)
    first_get = next(p for m, p in w.calls if m == "GET" and p.startswith("/v1/objects"))
    assert f"after={saved}" in first_get
