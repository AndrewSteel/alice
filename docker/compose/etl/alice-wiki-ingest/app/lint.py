"""Nightly wiki lint (PROJ-130): orchestration, persistent state and the schedule.

One run = the mechanical part over the whole wiki (one commit), then the LLM part over the page groups that
contain changed pages (one commit per group, with a time budget), then the report `wiki/LINT.md` (one commit).
All writes go through the register (the only git writer) and under the same write lock as the ingest, so lint
and ingest never write at the same time and the lint always applies its changes to the current pages.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from datetime import datetime, timezone

from . import lintmech as M
from . import lintllm as L
from . import pages as P
from .config import Settings
from .lintreport import Report, render
from .llm import InvalidAnswer, LlmClient, LlmError, LlmTimeout, LlmUnavailable, Preempted
from .registry import RegistryConflict, RegistryUnavailable
from .store import LINT_PATH, UNAVAILABLE, StageState, WikiStore

logger = logging.getLogger("alice-wiki-ingest")
REBUILD_ACTIVE = ("running", "paused", "waiting")


class AlreadyRunning(Exception):
    pass


def page_hash(page: P.Page) -> str:
    return hashlib.sha1(page.render().encode()).hexdigest()


# ---------------------------------------------------------------- PostgreSQL
class LintState:
    """What the lint needs from PostgreSQL: the register's sources (read only), the page contents that the
    LLM part has checked, a running rebuild from `wiki`, and the last run for the status endpoint."""

    def __init__(self, state: StageState):
        self.state = state

    async def _pool(self):
        return await self.state.connect()

    async def sources(self, ids) -> dict[str, M.SourceInfo]:
        ids = sorted(set(ids))
        out: dict[str, M.SourceInfo] = {}
        pool = await self._pool()
        async with pool.acquire() as con:
            for i in range(0, len(ids), 5000):
                rows = await con.fetch("SELECT id, deleted, title, EXTRACT(EPOCH FROM created_at) AS created "
                                       "FROM alice.sources WHERE id = ANY($1::text[])", ids[i:i + 5000])
                for r in rows:
                    out[r["id"]] = M.SourceInfo(bool(r["deleted"]), r["title"] or "", float(r["created"] or 0))
        return out

    async def checked(self) -> dict[str, str]:
        pool = await self._pool()
        async with pool.acquire() as con:
            return {r["page_id"]: r["checked_hash"] for r in await con.fetch(
                "SELECT page_id, checked_hash FROM alice.wiki_lint_pages")}

    async def mark_checked(self, hashes: dict[str, str]) -> None:
        if not hashes:
            return
        pool = await self._pool()
        async with pool.acquire() as con:
            await con.executemany(
                "INSERT INTO alice.wiki_lint_pages (page_id, checked_hash) VALUES ($1, $2) "
                "ON CONFLICT (page_id) DO UPDATE SET checked_hash = EXCLUDED.checked_hash, checked_at = NOW()",
                list(hashes.items()))

    async def prune(self, keep: set[str]) -> None:
        pool = await self._pool()
        async with pool.acquire() as con:
            await con.execute("DELETE FROM alice.wiki_lint_pages WHERE page_id <> ALL($1::text[])", sorted(keep))

    async def rebuild_from_wiki(self) -> bool:
        pool = await self._pool()
        async with pool.acquire() as con:
            return bool(await con.fetchval("SELECT 1 FROM alice.rebuild_runs WHERE start_stage = 'wiki' "
                                           "AND state = ANY($1::text[]) LIMIT 1", list(REBUILD_ACTIVE)))

    async def save_last(self, summary: dict) -> None:
        pool = await self._pool()
        async with pool.acquire() as con:
            await con.execute("INSERT INTO alice.wiki_lint_state (id, last_run) VALUES (1, $1::jsonb) "
                              "ON CONFLICT (id) DO UPDATE SET last_run = EXCLUDED.last_run, saved_at = NOW()",
                              json.dumps(summary))

    async def load_last(self) -> dict | None:
        pool = await self._pool()
        async with pool.acquire() as con:
            raw = await con.fetchval("SELECT last_run FROM alice.wiki_lint_state WHERE id = 1")
        return json.loads(raw) if raw else None


# ---------------------------------------------------------------- the lint
class AbortLlm(Exception):
    """The LLM part cannot go on (gateway down, timeout, rebuild started): the rest stays pending."""


class Linter:
    def __init__(self, settings: Settings, store: WikiStore, registry, llm: LlmClient, state: LintState,
                 mono=time.monotonic, now=lambda: datetime.now(timezone.utc)):
        self.s, self.store, self.registry, self.llm, self.state = settings, store, registry, llm, state
        self.mono, self.now = mono, now
        self.running = False
        self.last: dict | None = None
        self.unavailable_reason = ""
        self.task: asyncio.Task | None = None

    # ---------------------------------------------------------------- health, status
    def health(self) -> tuple[list[str], list[str]]:
        return ([f"Wiki-Lint: {self.unavailable_reason}"] if self.unavailable_reason else []), []

    async def status(self) -> dict:
        if self.last is None:
            try:
                self.last = await self.state.load_last()
            except UNAVAILABLE:
                pass
        return {"running": self.running, "enabled": self.s.lint_enabled, "last": self.last,
                "next": self.s.next_lint(self.now()).isoformat()}

    # ---------------------------------------------------------------- start
    def start(self, mechanical_only: bool = False) -> asyncio.Task:
        """Start a run in the background; AlreadyRunning if one is in progress (AK-2)."""
        if self.running:
            raise AlreadyRunning("Ein Lint läuft bereits")
        self.running = True  # set before the task starts: no second start can slip in
        self.task = asyncio.create_task(self._guarded(mechanical_only))
        return self.task

    async def _guarded(self, mechanical_only: bool):
        try:
            return await self._run(mechanical_only)
        finally:
            self.running = False

    async def run(self, mechanical_only: bool = False) -> Report | None:
        """Start and wait (tests)."""
        return await self.start(mechanical_only)

    # ---------------------------------------------------------------- one run
    async def _run(self, mechanical_only: bool) -> Report | None:
        t0 = self.mono()
        report = Report(self.now(), "mechanical" if mechanical_only else "full")
        sources: dict[str, M.SourceInfo] = {}
        titles: dict[str, str] = {}
        try:
            written = await self._mechanical(report, sources, titles, mechanical_only, t0)
            self.unavailable_reason = ""
            if not written:
                await self._llm_part(report, sources, titles, t0)
                report.duration = self.mono() - t0
                await self._write_report(report, sources, titles)
        except (RegistryUnavailable, RegistryConflict, *UNAVAILABLE) as exc:
            self.unavailable_reason = f"Register oder PostgreSQL nicht erreichbar: {str(exc)[:200]}"
            logger.warning("Wiki lint did not run to the end (%s)", self.unavailable_reason)
            return None
        except Exception as exc:  # the register writes atomically: nothing half written is left behind
            logger.exception("Wiki lint crashed")
            report.llm_status, report.llm_reason = "failed", f"{exc.__class__.__name__}: {str(exc)[:200]}"
            report.duration = self.mono() - t0
            try:
                await self._write_report(report, sources, titles)
            except Exception:
                logger.warning("Wiki lint: the report could not be written after the error")
        self.last = report.summary()
        try:
            await self.state.save_last(self.last)
        except UNAVAILABLE as exc:
            logger.warning("Wiki lint: status not saved: %s", exc)
        logger.info("Wiki lint finished: %s", self.last)
        return report

    # ---------------------------------------------------------------- class 1
    async def _mechanical(self, report: Report, sources: dict, titles: dict, mechanical_only: bool, t0: float) -> bool:
        """The mechanical part under the write lock (one commit). True if the report was written with it
        because no LLM part follows."""
        store = self.store
        async with store.lock:
            await store.refresh()
            sources.update(await self.state.sources(M.referenced_sources(store.pages.values())))
            mech = await M.mechanical(store, sources, self.s.language)
            report.fixes, report.sourceless, report.broken = mech.fixes, mech.sourceless, mech.broken
            titles.update(mech.titles)
            if mechanical_only:
                report.llm_status = "mechanical_only"
            elif await self.state.rebuild_from_wiki():
                report.llm_status = "skipped_rebuild"
                logger.info("Wiki lint: rebuild from `wiki` running, only the mechanical part")
            elif store.schema() is None:
                report.llm_status = "paused_schema"
                logger.warning("wiki/SCHEMA.md is missing, empty or unreadable: the LLM part of the lint is paused")
            files = dict(mech.files)
            no_llm = report.llm_status != "full"
            if no_llm:
                report.duration = self.mono() - t0
                self._review(report, mech.final)
                titles.update({pid: p.title for pid, p in mech.final.items()})
                files[LINT_PATH] = render(report, self.s.language, titles, set(mech.final), sources, self.s.timezone)
            if files:
                n = mech.fixes.total
                msg = f"wiki-lint: {n} mechanical repairs" if n else "wiki-lint: report"
                await self.registry.commit(files, msg)
                store.apply_written(files, mech.pages)
            return no_llm

    def _review(self, report: Report, pages: dict[str, P.Page]) -> None:
        report.orphans = M.orphans(pages)
        pairs, more = M.duplicate_suspects(pages, self.s.lint_max_suspects)
        report.suspects = [({"id": a, "sources": pages[a].sources}, {"id": b, "sources": pages[b].sources})
                           for a, b in pairs]
        report.suspects_more = more

    async def _write_report(self, report: Report, sources: dict, titles: dict) -> None:
        async with self.store.lock:
            pages = self.store.pages
            self._review(report, pages)
            titles.update({pid: p.title for pid, p in pages.items()})
            text = render(report, self.s.language, titles, set(pages), sources, self.s.timezone)
            await self.registry.commit({LINT_PATH: text}, "wiki-lint: report")
            self.store.apply_written({LINT_PATH: text}, {})

    # ---------------------------------------------------------------- class 2
    async def _llm_part(self, report: Report, sources: dict, titles: dict, t0: float) -> None:
        store, s = self.store, self.s
        started = self.mono()
        checked = await self.state.checked()
        hashes = {}
        for n, (pid, page) in enumerate(store.pages.items()):
            hashes[pid] = page_hash(page)
            await M._yield(n)
        pending = sorted(pid for pid in hashes if checked.get(pid) != hashes[pid])  # AK-7: first run → all
        pending_set = set(pending)
        done: set[str] = set()  # handled in this run (also discarded groups: they are not tried again tonight)
        ok: set[str] = set()  # checked and marked
        graph = L.Graph(store)
        system = L.system_prompt(s.language, s.language_name, store.schema() or "")
        try:
            while True:
                left = [p for p in pending if p not in done and p in store.pages]
                if not left:
                    break
                if self.mono() - started >= s.lint_budget_seconds:  # AK-5: the running group was finished
                    report.llm_status = "budget"
                    break
                if await self.state.rebuild_from_wiki():
                    raise AbortLlm("Neuaufbau ab wiki gestartet")
                await self._group(left[0], graph, system, report, titles, pending_set, done, ok)
        except AbortLlm as exc:
            report.llm_status, report.llm_reason = "aborted", str(exc)
            logger.warning("Wiki lint: LLM part aborted, the pages stay pending: %s", exc)
        report.backlog = len([p for p in pending if p in store.pages and p not in ok])
        if report.llm_status in ("full", "budget"):
            await self.state.prune(set(store.pages))

    async def _group(self, seed: str, graph: L.Graph, system: str, report: Report, titles: dict,
                     pending: set[str], done: set[str], ok: set[str]) -> None:
        store, s = self.store, self.s
        members = graph.group(seed, s.lint_max_group_pages)
        work = {pid: store.pages[pid].copy() for pid in members}
        titles.update({pid: p.title for pid, p in work.items()})
        done.add(seed)
        report.groups_checked += 1
        try:
            prompt = L.render_group(members, graph, s.lint_max_statements)
            while True:
                try:
                    answer = await self.llm.ask(system, prompt)
                    break
                except Preempted:
                    # PROJ-154: aborted for a chat request. No failure, no pause: the next call waits in the
                    # gateway until the chat has finished.
                    logger.info("Wiki lint: group %s aborted for a chat request, asking again", seed)
            changes = L.check_answer(answer, work, s.language)
        except (LlmUnavailable, LlmTimeout) as exc:
            raise AbortLlm(str(exc)) from None
        except (InvalidAnswer, LlmError) as exc:
            reason = "ungültiges Format der Antwort" if isinstance(exc, InvalidAnswer) else str(exc)
            report.rejected.append({"pages": [(p, work[p].title) for p in members], "reason": reason})
            logger.warning("Wiki lint: answer for group %s discarded: %s", seed, reason)
            return
        except L.Discarded as exc:
            report.rejected.append({"pages": [(p, work[p].title) for p in members], "reason": str(exc)})
            logger.warning("Wiki lint: answer for group %s discarded: %s", seed, exc)
            return
        async with store.lock:  # replay onto the current pages (an ingest may have changed them meanwhile)
            await store.refresh()
            fresh = {pid: store.pages[pid].copy() for pid in members if pid in store.pages}
            res = L.apply_changes(changes, fresh, titles, s.language)
            files, out_pages = {}, {}
            for pid, page in fresh.items():
                text = page.render()
                if text != store.pages[pid].render():
                    files[page.path] = text
                    out_pages[pid] = page
            if files:
                names = ", ".join(sorted(p.title for p in out_pages.values()))[:200]
                await self.registry.commit(files, f"wiki-lint: {len(files)} pages ({names})")
                store.apply_written(files, out_pages)
                graph.update(out_pages)
        for m in res.marked:
            report.marked.append({**m, "kind": m["state"]})
        report.crossrefs.extend(res.crossrefs)
        if res.dropped:  # AK-38: something does not fit any more, the pages stay pending
            logger.info("Wiki lint: %d change(s) dropped for group %s (pages changed meanwhile)", res.dropped, seed)
            return
        group = set(members)
        covered = {seed} | {q for q in members if q in pending and q in store.pages and graph.neighbours(q) <= group}
        done |= covered
        mark = {q for q in members if q in store.pages and (q in covered or q not in pending)}
        await self.state.mark_checked({q: page_hash(store.pages[q]) for q in mark})
        ok |= covered


# ---------------------------------------------------------------- schedule
class LintScheduler:
    """Starts the lint at the configured time (AK-1). A run that is still going at the next time is not
    started twice (AK-2); a restart at the planned time does not catch up (EC-10)."""

    def __init__(self, linter: Linter, settings: Settings):
        self.linter, self.s = linter, settings
        self.next_run = settings.next_lint(linter.now())

    def tick(self) -> bool:
        now = self.linter.now()
        if now < self.next_run:
            return False
        self.next_run = self.s.next_lint(now)
        try:
            self.linter.start()
        except AlreadyRunning:
            logger.info("Wiki lint: still running at the planned time, not started twice")
            return False
        return True

    async def loop(self) -> None:
        while True:
            try:
                self.tick()
            except Exception:
                logger.exception("lint scheduler")
            await asyncio.sleep(20)
