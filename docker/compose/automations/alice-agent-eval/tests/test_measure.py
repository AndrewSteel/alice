import json
import os

import httpx

from app import measure
from app.catalog import load_catalog
from app.targets import ChatStreamTarget, PrototypeTarget

from .conftest import mock_client, sse

ROOT = os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "..")


def answers_by_question(questions):
    """Perfect target for the example catalog: core statement and source named in the text."""
    table = {
        "Stromrechnung 2024": ("123,45 EUR (Stromrechnung Stadtwerke Musterstadt 2024)", ["doc000000001"]),
        "Kuendigungsfrist": ("3 Monate (Mietvertrag Musterweg 5)", ["doc000000002"]),
        "Testbank": ("2.050,00 EUR (Wertpapierabrechnung Testbank Kauf Januar)", ["doc000000003"]),
        "Kaltmiete": ("973,45 EUR (Mietvertrag Musterweg 5)", ["doc000000002"]),
        "Inspektionstermin": ("14.03. (Autohaus Beispiel)", ["mail00000001"]),
        "Zahnarztkontrolle": ("Montag (Zahnarztpraxis Muster)", ["mail00000002"]),
        "Vermieterin": ("Frau Beispiel ([Mietwohnung Musterweg](/wiki/wiki-mietwohnung))", ["wiki-mietwohnung"]),
        "Mietkaution": ("2.550,00 EUR (Mietwohnung Musterweg)", ["wiki-mietwohnung"]),
    }
    for key, (text, srcs) in table.items():
        if key in questions:
            return {"answer": text, "sources": [{"id": s} for s in srcs],
                    "tool_calls": [{"name": "search_documents", "arguments": {"query": key}, "result": {}}]}
    raise AssertionError(questions)


def prototype_handler(request: httpx.Request):
    return httpx.Response(200, json=answers_by_question(json.loads(request.content)["question"]))


def test_run_with_perfect_prototype(example_catalog_path, capsys):  # AK-4
    qs = load_catalog(example_catalog_path)
    results = measure.run(qs, PrototypeTarget("http://t", 5, mock_client(prototype_handler)))
    s = measure.report(results)
    out = capsys.readouterr().out
    assert s["content_rate"] == 100.0 and s["source_rate"] == 100.0 and s["content"] == 8
    assert "dok-1" in out and "Inhalt richtig" in out and "Quelle genannt" in out
    assert "Inhaltsquote: 100.0 %" in out and "Quellenquote: 100.0 %" in out
    for cat in ("dokument", "mehrschrittig", "mail", "wiki"):
        assert cat in out
    assert "Median" in out and "Maximum" in out


def test_rates_are_separate_per_category(example_catalog_path):  # AK-4
    def handler(request):
        question = json.loads(request.content)["question"]
        body = answers_by_question(question)
        if "Mietkaution" in question:
            body["answer"] = "keine Ahnung"                        # content and source missing
        if "Zahnarzt" in question:
            body["answer"] = "Montag"                              # content right, source not named
        return httpx.Response(200, json=body)
    results = measure.run(load_catalog(example_catalog_path), PrototypeTarget("http://t", 5, mock_client(handler)))
    s = measure.summary(results)
    assert (s["per_category"]["wiki"]["content_rate"], s["per_category"]["wiki"]["source_rate"]) == (50.0, 50.0)
    assert (s["per_category"]["mail"]["content_rate"], s["per_category"]["mail"]["source_rate"]) == (100.0, 50.0)
    assert (s["content_rate"], s["source_rate"]) == (87.5, 75.0)
    assert s["per_category"]["dokument"]["source_rate"] == 100.0


def test_source_only_in_side_channels_does_not_count(example_catalog_path):  # AK-5
    def handler(request):
        body = answers_by_question(json.loads(request.content)["question"])
        body["answer"] = body["answer"].split(" (")[0].split(" [")[0]      # core stays, source name removed
        body["sources"] = ["Stromrechnung Stadtwerke Musterstadt 2024", "Mietvertrag Musterweg 5", "wiki-mietwohnung"]
        body["tool_calls"][0]["result"] = body["sources"]
        return httpx.Response(200, json=body)
    results = measure.run(load_catalog(example_catalog_path), PrototypeTarget("http://t", 5, mock_client(handler)))
    s = measure.summary(results)
    assert s["content_rate"] == 100.0 and s["source_rate"] == 0.0


def test_error_and_timeout_count_as_wrong_and_run_continues(example_catalog_path):  # AK-8
    calls = []

    def handler(request):
        calls.append(1)
        n = len(calls)
        if n == 1:
            raise httpx.ReadTimeout("slow")
        if n == 2:
            return httpx.Response(500)
        if n == 3:
            return httpx.Response(200, text="not json")
        return httpx.Response(200, json=answers_by_question(json.loads(request.content)["question"]))
    results = measure.run(load_catalog(example_catalog_path), PrototypeTarget("http://t", 5, mock_client(handler)))
    assert len(results) == 8 and len(calls) == 8
    assert [(r.verdict.content, r.verdict.source) for r in results[:3]] == [(False, False)] * 3
    assert all(r.verdict.reason.startswith("Fehler/Zeitüberschreitung") for r in results[:3])
    assert all(r.error for r in results[:3]) and not any(r.error for r in results[3:])
    assert all(r.verdict.content and r.verdict.source for r in results[3:])


def chat_handler(request: httpx.Request):
    assert request.headers["authorization"] == "Bearer tok"
    body = json.loads(request.content)
    assert body["content"] and len(body["session_id"]) == 36
    ans = answers_by_question(body["content"])
    half = len(ans["answer"]) // 2
    events = [{"type": "path", "path": "LLM_ONLY"}, {"type": "thinking", "content": "123,45 Rechnung"},
              {"type": "tool_start", "tool": "search_documents", "query": "x", "status": "Suche"},
              {"type": "tool_end", "tool": "search_documents", "ok": True, "summary": "1 Treffer"},
              {"type": "vision_results", "results": [{"source_id": s["id"], "filename": s["id"]} for s in ans["sources"]]},
              {"type": "wiki_pages", "ids": [s["id"] for s in ans["sources"]]},
              {"type": "token", "content": ans["answer"][:half]}, {"type": "token", "content": ans["answer"][half:]},
              {"type": "done", "usage": {}}, "[DONE]"]
    return httpx.Response(200, content=sse(*events), headers={"content-type": "text/event-stream"})


def test_chat_stream_sse_target_reads_full_answer(example_catalog_path):  # AK-7
    target = ChatStreamTarget("http://t", "tok", 5, mock_client(chat_handler))
    results = measure.run(load_catalog(example_catalog_path), target)
    s = measure.summary(results)
    assert s["content_rate"] == 100.0 and s["source_rate"] == 100.0


def test_chat_stream_thinking_and_side_channels_do_not_count_as_answer():  # AK-5, AK-7
    target = ChatStreamTarget("http://t", "tok", 5, mock_client(chat_handler))
    ans = target.ask("Wie hoch war die Stromrechnung 2024?")
    assert ans.text == "123,45 EUR (Stromrechnung Stadtwerke Musterstadt 2024)"
    assert ans.sources == ["doc000000001", "doc000000001", "doc000000001"]   # delivered, informational only
    assert ans.tool_calls == [{"name": "search_documents", "query": "x", "status": "Suche", "ok": True,
                               "summary": "1 Treffer"}]


def test_chat_stream_error_event_is_wrong():
    def handler(request):
        return httpx.Response(200, content=sse({"type": "error", "message": "Interner Fehler"}, "[DONE]"))
    results = measure.run(load_catalog("corpus/catalog.example.json"),
                          ChatStreamTarget("http://t", "tok", 5, mock_client(handler)))
    assert not any(r.verdict.content or r.verdict.source for r in results)
    assert "Interner Fehler" in results[0].verdict.reason and "Interner Fehler" in results[0].error


def test_main_aborts_on_invalid_catalog(tmp_path, capsys):  # AK-3
    f = tmp_path / "c.json"
    f.write_text(json.dumps({"questions": [{"id": "kaputt-7", "category": "mail", "question": "?", "core": ["a"]}]}))
    code = measure.main(["--catalog", str(f), "--target", "prototype", "--url", "http://unused"])
    err = capsys.readouterr().err
    assert code == 2 and "kaputt-7" in err and "sources" in err


def test_main_uses_catalog_from_given_path_outside_repo(tmp_path, monkeypatch, capsys):  # AK-6
    f = tmp_path / "outside.json"
    f.write_text(json.dumps({"questions": [{"id": "ext-1", "category": "wiki", "question": "Wer?", "core": ["Beispiel"],
                                            "sources": ["wiki-x"]}]}))
    monkeypatch.setattr(measure, "PrototypeTarget",
                        lambda url, timeout: PrototypeTarget(url, timeout, mock_client(
                            lambda r: httpx.Response(200, json={"answer": "Beispiel (wiki-x)", "sources": []}))))
    out_json = tmp_path / "out.json"
    code = measure.main(["--catalog", str(f), "--target", "prototype", "--url", "http://t", "--json-out", str(out_json)])
    assert code == 0 and "ext-1" in capsys.readouterr().out
    assert json.loads(out_json.read_text())["summary"]["total"] == 1


def test_catalog_and_result_locations_are_gitignored():  # AK-6
    with open(os.path.join(ROOT, ".gitignore"), encoding="utf-8") as f:
        lines = {line.strip() for line in f}
    base = "docker/compose/automations/alice-agent-eval"
    assert f"{base}/catalogs/" in lines and f"{base}/catalog.local.json" in lines
    assert f"{base}/results/" in lines


def test_result_file_has_answer_tool_calls_and_error(tmp_path, example_catalog_path):  # AK-23
    n = []

    def handler(request):
        n.append(1)
        if len(n) == 1:
            return httpx.Response(500)
        return httpx.Response(200, json=answers_by_question(json.loads(request.content)["question"]))
    out = tmp_path / "r" / "res.json"                      # directory is created
    from app import catalog
    import app.measure as m
    results = m.run(catalog.load_catalog(example_catalog_path), PrototypeTarget("http://t", 5, mock_client(handler)))
    doc = m.result_document("prototype", results)
    out.parent.mkdir()
    out.write_text(json.dumps(doc, ensure_ascii=False))
    doc = json.loads(out.read_text())
    first, second = doc["questions"][:2]
    assert first["error"] == "HTTP 500" and first["answer"] == "" and first["content"] is False
    assert second["answer"].startswith("3 Monate") and second["tool_calls"][0]["name"] == "search_documents"
    assert doc["target"] == "prototype"


def test_summarize_means_over_several_runs(tmp_path, example_catalog_path, capsys):  # AK-24
    files = []
    for run_no, broken in enumerate(["", "Mietkaution", "Mietkaution"]):
        def handler(request, broken=broken):
            body = answers_by_question(json.loads(request.content)["question"])
            if broken and broken in json.loads(request.content)["question"]:
                body["answer"] = "weiss ich nicht"
            return httpx.Response(200, json=body)
        results = measure.run(load_catalog(example_catalog_path), PrototypeTarget("http://t", 5, mock_client(handler)))
        f = tmp_path / f"run{run_no}.json"
        f.write_text(json.dumps(measure.result_document("prototype", results)))
        files.append(str(f))
    assert measure.main(["--summarize", *files]) == 0
    out = capsys.readouterr().out
    # content: 100, 87.5, 87.5 -> 91.7; wiki: 100, 50, 50 -> 66.7
    assert "Ziel prototype: Mittel über 3" in out
    assert "Inhaltsquote 91.7 %" in out and "Quellenquote 91.7 %" in out
    assert "wiki" in out and "Inhalt  66.7 %" in out


def test_chat_stream_needs_token(monkeypatch, capsys):
    monkeypatch.delenv("CHAT_STREAM_TOKEN", raising=False)
    assert measure.main(["--target", "chat-stream", "--url", "http://t"]) == 2
    assert "CHAT_STREAM_TOKEN" in capsys.readouterr().err


def test_min_rate_exit_code(monkeypatch):
    monkeypatch.setattr(measure, "PrototypeTarget",
                        lambda url, timeout: PrototypeTarget(url, timeout, mock_client(
                            lambda r: httpx.Response(200, json={"answer": "nix", "sources": []}))))
    assert measure.main(["--target", "prototype", "--url", "http://t", "--min-rate", "80"]) == 1
