"""Measurement script of the agent spike (PROJ-133).

  python -m app.measure --target prototype --url http://alice-agent-pai:8090
  CHAT_STREAM_TOKEN=<jwt> python -m app.measure --target chat-stream --url http://alice-chat-stream:8003 \
      --catalog /path/outside/repo/catalog.json

Per question: correct/wrong with reason and response time; then overall rate, rate per category,
median and maximum response time. A failing question (error, timeout) counts as wrong and the run continues.
Exit code: 0 = measured, 2 = invalid catalog or arguments; with --min-rate 1 if the overall rate is lower.
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from dataclasses import dataclass

from .catalog import CATEGORIES, REASON_ERROR, Answer, CatalogError, Question, Verdict, load_catalog, score
from .targets import ChatStreamTarget, PrototypeTarget, TargetError

DEFAULT_CATALOG = os.path.join(os.path.dirname(__file__), "..", "corpus", "catalog.example.json")


@dataclass
class Result:
    question: Question
    verdict: Verdict
    seconds: float


def run(questions: list[Question], target) -> list[Result]:
    results: list[Result] = []
    for q in questions:
        t0 = time.monotonic()
        try:
            verdict = score(q, target.ask(q.question))
        except TargetError as exc:
            verdict = Verdict(False, f"{REASON_ERROR}: {exc}"[:200])
        except Exception as exc:  # a broken answer must not stop the run (AK-8)
            verdict = Verdict(False, f"{REASON_ERROR}: {exc.__class__.__name__}")
        results.append(Result(q, verdict, time.monotonic() - t0))
    return results


def rate(rs: list[Result]) -> float:
    return 100.0 * sum(r.verdict.correct for r in rs) / len(rs) if rs else 0.0


def summary(results: list[Result]) -> dict:
    times = [r.seconds for r in results]
    per_cat = {c: {"total": len([r for r in results if r.question.category == c]),
                   "correct": len([r for r in results if r.question.category == c and r.verdict.correct]),
                   "rate": rate([r for r in results if r.question.category == c])}
               for c in CATEGORIES}
    return {"total": len(results), "correct": sum(r.verdict.correct for r in results), "rate": rate(results),
            "per_category": per_cat,
            "median_seconds": statistics.median(times) if times else 0.0, "max_seconds": max(times, default=0.0)}


def report(results: list[Result], out=None) -> dict:
    out = out or sys.stdout
    for r in results:
        mark = "korrekt" if r.verdict.correct else "falsch "
        print(f"{r.question.id:<10} {r.question.category:<14} {mark}  {r.seconds:6.2f} s  {r.verdict.reason}", file=out)
    s = summary(results)
    print(f"\nGesamtquote: {s['rate']:.1f} % ({s['correct']}/{s['total']})", file=out)
    for c, v in s["per_category"].items():
        if v["total"]:
            print(f"  {c:<14} {v['rate']:5.1f} % ({v['correct']}/{v['total']})", file=out)
    print(f"Antwortzeit: Median {s['median_seconds']:.2f} s, Maximum {s['max_seconds']:.2f} s", file=out)
    return s


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Measure answer quality of an agent target against a question catalog.")
    p.add_argument("--catalog", default=DEFAULT_CATALOG, help="catalog JSON (default: synthetic example corpus)")
    p.add_argument("--target", choices=["prototype", "chat-stream"], required=True)
    p.add_argument("--url", required=True, help="base URL of the target")
    p.add_argument("--chat-path", default="/api/stream/chat",
                   help="chat-stream only: path (nginx: /api/stream/chat, container directly: /stream/chat)")
    p.add_argument("--timeout", type=float, default=180.0, help="seconds per question")
    p.add_argument("--min-rate", type=float, default=None, help="exit 1 if the overall rate (%%) is lower")
    p.add_argument("--json-out", default=None, help="write the per-question results and the summary as JSON")
    args = p.parse_args(argv)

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
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump({"summary": s, "questions": [
                {"id": r.question.id, "category": r.question.category, "correct": r.verdict.correct,
                 "reason": r.verdict.reason, "seconds": round(r.seconds, 3)} for r in results]}, f, indent=2,
                ensure_ascii=False)
    if args.min_rate is not None and s["rate"] < args.min_rate:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
