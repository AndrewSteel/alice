"""Measurement script of the agent spike (PROJ-133).

  python -m app.measure --target prototype --url http://alice-agent-pai:8071 --json-out results/pai-1.json
  CHAT_STREAM_TOKEN=<jwt> python -m app.measure --target chat-stream --url http://alice-chat-stream:8003 \
      --chat-path /stream/chat --catalog /path/outside/repo/catalog.json --json-out results/chat-1.json
  python -m app.measure --summarize results/pai-1.json results/pai-2.json results/pai-3.json

Per question two separate values, for every target by the same rule (see catalog.py):
content right/wrong and source named/not named (in the answer text), plus the response time. Then both rates
overall and per category, median and maximum response time. A failing question (error, timeout) counts as wrong in
both rates and the run continues. The result file holds answer text, tool calls and error text per question and
contains private data: keep it in `results/` (gitignored), never commit it.
Exit code: 0 = measured, 2 = invalid catalog or arguments; with --min-rate 1 if the content rate is lower.
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from dataclasses import dataclass, field

from .catalog import CATEGORIES, REASON_ERROR, Answer, CatalogError, Question, Verdict, load_catalog, score
from .targets import ChatStreamTarget, PrototypeTarget, TargetError

DEFAULT_CATALOG = os.path.join(os.path.dirname(__file__), "..", "corpus", "catalog.example.json")


@dataclass
class Result:
    question: Question
    verdict: Verdict
    seconds: float
    answer: Answer = field(default_factory=Answer)
    error: str = ""


def run(questions: list[Question], target) -> list[Result]:
    results: list[Result] = []
    for q in questions:
        t0 = time.monotonic()
        answer, error = Answer(), ""
        try:
            answer = target.ask(q.question)
            verdict = score(q, answer)
        except TargetError as exc:
            error = str(exc)
            verdict = Verdict(False, False, f"{REASON_ERROR}: {error}"[:200])
        except Exception as exc:  # a broken answer must not stop the run (AK-8)
            error = f"{exc.__class__.__name__}: {exc}"
            verdict = Verdict(False, False, f"{REASON_ERROR}: {exc.__class__.__name__}")
        results.append(Result(q, verdict, time.monotonic() - t0, answer, error))
    return results


def _rate(rs: list[Result], key: str) -> float:
    return 100.0 * sum(getattr(r.verdict, key) for r in rs) / len(rs) if rs else 0.0


def summary(results: list[Result]) -> dict:
    times = [r.seconds for r in results]
    per_cat = {}
    for c in CATEGORIES:
        rs = [r for r in results if r.question.category == c]
        per_cat[c] = {"total": len(rs), "content": sum(r.verdict.content for r in rs),
                      "source": sum(r.verdict.source for r in rs),
                      "content_rate": _rate(rs, "content"), "source_rate": _rate(rs, "source")}
    return {"total": len(results), "content": sum(r.verdict.content for r in results),
            "source": sum(r.verdict.source for r in results),
            "content_rate": _rate(results, "content"), "source_rate": _rate(results, "source"),
            "per_category": per_cat,
            "median_seconds": statistics.median(times) if times else 0.0, "max_seconds": max(times, default=0.0)}


def report(results: list[Result], out=None) -> dict:
    out = out or sys.stdout
    for r in results:
        content = "Inhalt richtig" if r.verdict.content else "Inhalt falsch "
        source = "Quelle genannt" if r.verdict.source else "Quelle nicht genannt"
        print(f"{r.question.id:<10} {r.question.category:<14} {content}  {source:<20} {r.seconds:6.2f} s  "
              f"{r.verdict.reason}", file=out)
    s = summary(results)
    print(f"\nInhaltsquote: {s['content_rate']:.1f} % ({s['content']}/{s['total']})   "
          f"Quellenquote: {s['source_rate']:.1f} % ({s['source']}/{s['total']})", file=out)
    for c, v in s["per_category"].items():
        if v["total"]:
            print(f"  {c:<14} Inhalt {v['content_rate']:5.1f} % ({v['content']}/{v['total']})   "
                  f"Quelle {v['source_rate']:5.1f} % ({v['source']}/{v['total']})", file=out)
    print(f"Antwortzeit: Median {s['median_seconds']:.2f} s, Maximum {s['max_seconds']:.2f} s", file=out)
    return s


def result_document(target: str, results: list[Result]) -> dict:
    """The result file: summary plus, per question, verdict, answer text, tool calls and error text."""
    return {"target": target, "summary": summary(results), "questions": [
        {"id": r.question.id, "category": r.question.category, "question": r.question.question,
         "content": r.verdict.content, "source": r.verdict.source, "reason": r.verdict.reason,
         "seconds": round(r.seconds, 3), "answer": r.answer.text, "tool_calls": r.answer.tool_calls,
         "delivered_sources": r.answer.sources, "error": r.error} for r in results]}


def summarize_files(paths: list[str], out=None) -> int:
    """Mean over several result files of the same target (AK-24): content and source rate, overall and per category."""
    out = out or sys.stdout
    by_target: dict[str, list[dict]] = {}
    for path in paths:
        try:
            with open(path, encoding="utf-8") as f:
                doc = json.load(f)
            by_target.setdefault(str(doc["target"]), []).append(doc["summary"])
        except (OSError, ValueError, KeyError, TypeError) as exc:
            print(f"Ergebnisdatei nicht lesbar ({path}): {exc}", file=sys.stderr)
            return 2
    for target, sums in by_target.items():
        n = len(sums)
        mean = lambda vals: sum(vals) / len(vals)  # noqa: E731
        print(f"Ziel {target}: Mittel über {n} Lauf/Läufe", file=out)
        print(f"  Inhaltsquote {mean([x['content_rate'] for x in sums]):.1f} % "
              f"(Einzelläufe: {', '.join(f'{x['content_rate']:.1f}' for x in sums)})", file=out)
        print(f"  Quellenquote {mean([x['source_rate'] for x in sums]):.1f} % "
              f"(Einzelläufe: {', '.join(f'{x['source_rate']:.1f}' for x in sums)})", file=out)
        for c in CATEGORIES:
            cats = [x["per_category"][c] for x in sums if x["per_category"][c]["total"]]
            if cats:
                print(f"    {c:<14} Inhalt {mean([x['content_rate'] for x in cats]):5.1f} %   "
                      f"Quelle {mean([x['source_rate'] for x in cats]):5.1f} %", file=out)
        print(f"  Antwortzeit: Median im Mittel {mean([x['median_seconds'] for x in sums]):.2f} s, "
              f"Maximum im Mittel {mean([x['max_seconds'] for x in sums]):.2f} s", file=out)
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Measure answer quality of an agent target against a question catalog.")
    p.add_argument("--summarize", nargs="+", metavar="RESULT.json",
                   help="print the mean over result files (per target) and exit")
    p.add_argument("--catalog", default=DEFAULT_CATALOG, help="catalog JSON (default: synthetic example corpus)")
    p.add_argument("--target", choices=["prototype", "chat-stream"])
    p.add_argument("--url", help="base URL of the target")
    p.add_argument("--chat-path", default="/api/stream/chat",
                   help="chat-stream only: path (nginx: /api/stream/chat, container directly: /stream/chat)")
    p.add_argument("--timeout", type=float, default=180.0, help="seconds per question")
    p.add_argument("--min-rate", type=float, default=None, help="exit 1 if the content rate (%%) is lower")
    p.add_argument("--json-out", default=None, help="write the result file (summary, answers, tool calls, errors)")
    args = p.parse_args(argv)

    if args.summarize:
        return summarize_files(args.summarize)
    if not args.target or not args.url:
        print("--target und --url sind erforderlich (oder --summarize mit Ergebnisdateien).", file=sys.stderr)
        return 2
    try:
        questions = load_catalog(args.catalog)
    except CatalogError as exc:
        print(f"Katalog ungültig – Messung abgebrochen: {exc}", file=sys.stderr)
        return 2
    if args.target == "chat-stream":
        token = os.environ.get("CHAT_STREAM_TOKEN", "")
        if not token:
            print("CHAT_STREAM_TOKEN (JWT eines Nutzers der Rolle haushalt/admin) fehlt.", file=sys.stderr)
            return 2
        target = ChatStreamTarget(args.url, token, args.timeout, path=args.chat_path)
    else:
        target = PrototypeTarget(args.url, args.timeout)

    results = run(questions, target)
    s = report(results)
    if args.json_out:
        os.makedirs(os.path.dirname(os.path.abspath(args.json_out)), exist_ok=True)
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump(result_document(args.target, results), f, indent=2, ensure_ascii=False)
    if args.min_rate is not None and s["content_rate"] < args.min_rate:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
