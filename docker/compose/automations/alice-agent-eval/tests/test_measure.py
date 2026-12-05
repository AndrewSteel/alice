import json

import httpx

from app import measure
from app.catalog import load_catalog
from app.targets import ChatStreamTarget, PrototypeTarget

from .conftest import mock_client, sse


def answers_by_question(questions):
    """Perfect target for the example catalog."""
    table = {
        "Stromrechnung 2024": ("123,45 EUR", ["Stromrechnung Stadtwerke Musterstadt 2024"]),
        "Kuendigungsfrist": ("3 Monate", ["Mietvertrag Musterweg 5"]),
        "Testbank": ("2.050,00 EUR", ["doc000000003"]),
        "Kaltmiete": ("973,45 EUR", ["doc000000002"]),
        "Inspektionstermin": ("14.03.", ["mail00000001"]),
        "Zahnarztkontrolle": ("Montag", ["mail00000002"]),
        "Vermieterin": ("Frau Beispiel", ["wiki-mietwohnung"]),
        "Mietkaution": ("2.550,00 EUR", ["wiki-mietwohnung"]),
    }
    for key, (text, srcs) in table.items():
        if key in questions:
            return {"answer": text, "sources": [{"id": s} for s in srcs], "tool_calls": []}
    raise AssertionError(questions)


def prototype_handler(request: httpx.Request):
    return httpx.Response(200, json=answers_by_question(json.loads(request.content)["question"]))


def test_run_with_perfect_prototype(example_catalog_path, capsys):  # AK-4
    qs = load_catalog(example_catalog_path)
    results = measure.run(qs, PrototypeTarget("http://t", 5, mock_client(prototype_handler)))
    s = measure.report(results)
    out = capsys.readouterr().out
    assert s["rate"] == 100.0 and s["correct"] == 8
    assert "dok-1" in out and "korrekt" in out
    assert "Gesamtquote: 100.0 %" in out
    for cat in ("dokument", "mehrschrittig", "mail", "wiki"):
        assert cat in out
    assert "Median" in out and "Maximum" in out


def test_per_category_rates_and_reasons(example_catalog_path, capsys):
    def handler(request):
        question = json.loads(request.content)["question"]
        body = answers_by_question(question)
        if "Mietkaution" in question:
            body["answer"] = "keine Ahnung"          # core missing
        if "Zahnarzt" in question:
            body["sources"] = []                      # source missing
        return httpx.Response(200, json=body)
    results = measure.run(load_catalog(example_catalog_path), PrototypeTarget("http://t", 5, mock_client(handler)))
    s = measure.summary(results)
    assert s["per_category"]["wiki"]["rate"] == 50.0
    assert s["per_category"]["mail"]["rate"] == 50.0
    assert s["per_category"]["dokument"]["rate"] == 100.0
    reasons = {r.question.id: r.verdict.reason for r in results if not r.verdict.correct}
    assert reasons == {"wiki-2": "Kernaussage fehlt", "mail-2": "Quelle fehlt"}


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
    assert [r.verdict.correct for r in results[:3]] == [False, False, False]
    assert all(r.verdict.reason.startswith("Fehler/Zeitüberschreitung") for r in results[:3])
    assert all(r.verdict.correct for r in results[3:])


def chat_handler(request: httpx.Request):
    assert request.headers["authorization"] == "Bearer tok"
    body = json.loads(request.content)
    assert body["content"] and len(body["session_id"]) == 36
    question = body["content"]
    ans = answers_by_question(question)
    half = len(ans["answer"]) // 2
    events = [{"type": "path", "path": "LLM_ONLY"}, {"type": "thinking", "content": "123,45 Rechnung"},
              {"type": "tool_start", "tool": "search_documents"},
              {"type": "vision_results", "results": [{"source_id": s["id"], "filename": s["id"]} for s in ans["sources"]]},
              {"type": "wiki_pages", "ids": [s["id"] for s in ans["sources"]]},
              {"type": "token", "content": ans["answer"][:half]}, {"type": "token", "content": ans["answer"][half:]},
              {"type": "done", "usage": {}}, "[DONE]"]
    return httpx.Response(200, content=sse(*events), headers={"content-type": "text/event-stream"})


def test_chat_stream_sse_target_reads_full_answer(example_catalog_path):  # AK-7
    target = ChatStreamTarget("http://t", "tok", 5, mock_client(chat_handler))
    results = measure.run(load_catalog(example_catalog_path), target)
    assert measure.summary(results)["rate"] == 100.0


def test_chat_stream_thinking_tokens_do_not_count_as_answer():
    target = ChatStreamTarget("http://t", "tok", 5, mock_client(chat_handler))
    ans = target.ask("Wie hoch war die Stromrechnung 2024?")
    assert ans.text == "123,45 EUR"


def test_chat_stream_error_event_is_wrong():
    def handler(request):
        return httpx.Response(200, content=sse({"type": "error", "message": "Interner Fehler"}, "[DONE]"))
    results = measure.run(load_catalog("corpus/catalog.example.json"),
                          ChatStreamTarget("http://t", "tok", 5, mock_client(handler)))
    assert not any(r.verdict.correct for r in results)
    assert "Interner Fehler" in results[0].verdict.reason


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
                            lambda r: httpx.Response(200, json={"answer": "Beispiel", "sources": ["wiki-x"]}))))
    out_json = tmp_path / "out.json"
    code = measure.main(["--catalog", str(f), "--target", "prototype", "--url", "http://t", "--json-out", str(out_json)])
    assert code == 0 and "ext-1" in capsys.readouterr().out
    assert json.loads(out_json.read_text())["summary"]["total"] == 1


def test_chat_stream_needs_token(monkeypatch, capsys):
    monkeypatch.delenv("CHAT_STREAM_TOKEN", raising=False)
    assert measure.main(["--target", "chat-stream", "--url", "http://t"]) == 2
    assert "CHAT_STREAM_TOKEN" in capsys.readouterr().err


def test_min_rate_exit_code(monkeypatch):
    monkeypatch.setattr(measure, "PrototypeTarget",
                        lambda url, timeout: PrototypeTarget(url, timeout, mock_client(
                            lambda r: httpx.Response(200, json={"answer": "nix", "sources": []}))))
    assert measure.main(["--target", "prototype", "--url", "http://t", "--min-rate", "80"]) == 1
