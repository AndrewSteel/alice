"""The report `wiki/LINT.md` of the nightly lint (PROJ-130): what was repaired, marked and is left to check.
Written in the wiki language; it is overwritten by every run (history in git) and is no wiki page."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime

from . import pages as P

T = {
    "de": {
        "title": "Wiki-Lint-Bericht", "time": "Zeitpunkt", "duration": "Dauer", "status": "Status",
        "backlog": "Rückstand LLM-Teil", "pages_unit": "ungeprüfte Seiten", "nothing": "Nichts zu tun.",
        "full": "vollständig", "mechanical_only": "nur mechanischer Teil (Einzel-Anstoß)",
        "skipped_rebuild": "LLM-Teil übersprungen wegen Neuaufbau", "paused_schema": "LLM-Teil pausiert: SCHEMA.md ist leer oder nicht lesbar",
        "budget": "LLM-Teil beendet: Zeitbudget erreicht", "aborted": "LLM-Teil abgebrochen",
        "failed": "Lauf abgebrochen",
        "fixed": "Automatisch behoben", "marked": "Markiert", "review": "Zu prüfen",
        "page_links": "Kaputte Seitenlinks zu Klartext", "rewritten": "Links auf zusammengeführte Seiten umgeschrieben",
        "source_links": "Quellenlinks auf unbekannte oder gelöschte Quellen entfernt", "dropped": "Aussagen ohne Quellenlink entfallen",
        "deleted": "Leere Seiten gelöscht", "recomputed": "Quellenangaben (sources) neu berechnet",
        "index": "Index-Korrekturen", "merges": "Zusammenführungen per Kennung", "ident": "Kennung",
        "contradictions": "Neue Widersprüche", "outdated": "Neu als veraltet markiert", "crossrefs": "Ergänzte Querverweise",
        "suspects": "Dubletten-Verdacht (ähnliche Namen, keine gemeinsame Kennung)", "sources": "Quellen",
        "orphans": "Verwaiste Seiten ohne Querverweis", "broken": "Seiten mit ungültigem Frontmatter",
        "sourceless": "Seiten mit Aussagen ohne Quellenlink", "statements": "Aussagen", "rejected": "Verworfene LLM-Antworten",
        "more": "weitere nicht aufgeführt", "gone": "gelöscht", "none": "keine", "with": "und",
        "group": "Seitengruppe", "reason": "Grund", "merged_into": "zusammengeführt in", "seconds": "s",
    },
    "en": {
        "title": "Wiki lint report", "time": "Time", "duration": "Duration", "status": "Status",
        "backlog": "Backlog of the LLM part", "pages_unit": "unchecked pages", "nothing": "Nothing to do.",
        "full": "complete", "mechanical_only": "mechanical part only (single trigger)",
        "skipped_rebuild": "LLM part skipped because of a rebuild", "paused_schema": "LLM part paused: SCHEMA.md is empty or unreadable",
        "budget": "LLM part ended: time budget reached", "aborted": "LLM part aborted", "failed": "Run aborted",
        "fixed": "Repaired automatically", "marked": "Marked", "review": "To review",
        "page_links": "Broken page links turned into plain text", "rewritten": "Links to merged pages rewritten",
        "source_links": "Source links to unknown or deleted sources removed", "dropped": "Statements without source link dropped",
        "deleted": "Empty pages deleted", "recomputed": "Page `sources` recomputed",
        "index": "Index corrections", "merges": "Merges by identifier", "ident": "Identifier",
        "contradictions": "New contradictions", "outdated": "Newly marked outdated", "crossrefs": "Cross references added",
        "suspects": "Suspected duplicates (similar names, no common identifier)", "sources": "Sources",
        "orphans": "Orphan pages without a cross reference", "broken": "Pages with invalid frontmatter",
        "sourceless": "Pages with statements without a source link", "statements": "Statements", "rejected": "Discarded LLM answers",
        "more": "more not listed", "gone": "deleted", "none": "none", "with": "and",
        "group": "Page group", "reason": "Reason", "merged_into": "merged into", "seconds": "s",
    },
}


@dataclass
class Report:
    started: datetime
    mode: str = "full"  # full | mechanical
    llm_status: str = "full"  # full | mechanical_only | skipped_rebuild | paused_schema | budget | aborted | failed
    llm_reason: str = ""
    duration: float = 0.0
    backlog: int = 0
    fixes: object = None  # lintmech.Fixes
    sourceless: list = field(default_factory=list)
    broken: list = field(default_factory=list)
    marked: list[dict] = field(default_factory=list)  # {"kind": contradiction|outdated, a/b: statement refs}
    crossrefs: list[dict] = field(default_factory=list)
    rejected: list[dict] = field(default_factory=list)  # {"pages": [(id, title)], "reason": str}
    suspects: list = field(default_factory=list)  # (page ref a, page ref b)
    suspects_more: int = 0
    orphans: list = field(default_factory=list)  # page refs
    groups_checked: int = 0

    def counts(self) -> dict:
        f = self.fixes
        return {"repaired": f.total if f else 0, "merges": len(f.merges) if f else 0,
                "marked": len(self.marked), "crossrefs": len(self.crossrefs), "suspects": len(self.suspects) + self.suspects_more,
                "orphans": len(self.orphans), "broken_pages": len(self.broken), "sourceless_pages": len(self.sourceless),
                "rejected": len(self.rejected), "backlog": self.backlog, "groups_checked": self.groups_checked}

    def summary(self) -> dict:
        return {"started": self.started.isoformat(), "duration_seconds": round(self.duration, 1), "mode": self.mode,
                "status": self.llm_status, "reason": self.llm_reason, "counts": self.counts()}


def _clean(text: str, limit: int = 140) -> str:
    text = re.sub(r"\[([^\]\n]*)\]\([a-z]+:[^)\s]*\)", r"\1", P.one_line(text))
    text = text.replace("|", "/")
    return text if len(text) <= limit else text[:limit - 1] + "…"


def render(report: Report, lang: str, titles: dict[str, str], live: set[str], sources: dict, timezone_name: str) -> str:
    t = T.get(lang, T["en"])

    def page(pid: str) -> str:
        title = (titles.get(pid) or pid).replace("[", "(").replace("]", ")")
        return f"[{title}](page:{pid})" if pid in live else f"{title} ({t['gone']})"

    def src(sid: str) -> str:
        info = sources.get(sid)
        if info is None or info.deleted:
            return sid
        title = (info.title or sid).replace("[", "(").replace("]", ")")
        return f"[{title}](src:{sid})"

    def srcs(ids) -> str:
        return ", ".join(src(s) for s in ids) or "-"

    f = report.fixes
    status = {"full": t["full"], "mechanical_only": t["mechanical_only"], "skipped_rebuild": t["skipped_rebuild"],
              "paused_schema": t["paused_schema"], "budget": t["budget"], "aborted": t["aborted"],
              "failed": t["failed"]}[report.llm_status]
    if report.llm_reason:
        status += f": {report.llm_reason}"
    out = [f"# {t['title']}", "",
           f"- {t['time']}: {report.started.strftime('%Y-%m-%d %H:%M')} ({timezone_name})",
           f"- {t['duration']}: {round(report.duration)} {t['seconds']}",
           f"- {t['status']}: {status}",
           f"- {t['backlog']}: {report.backlog} {t['pages_unit']}"]
    quiet = (not (f and f.total) and not report.marked and not report.crossrefs and not report.suspects
             and not report.orphans and not report.broken and not report.sourceless and not report.rejected)
    if quiet:
        out += ["", t["nothing"]]

    def section(title: str, items: list[str], count: int | None = None) -> None:
        if items:
            out.extend(["", f"### {title} ({count if count is not None else len(items)})", *items])

    out += ["", f"## {t['fixed']}"]
    if f:
        section(t["page_links"], [f"- {page(p)}: {n}" for p, n in sorted(f.page_links.items())], sum(f.page_links.values()))
        section(t["rewritten"], [f"- {page(p)}: {n}" for p, n in sorted(f.rewritten_links.items())], sum(f.rewritten_links.values()))
        section(t["source_links"], [f"- {page(p)}: {n}" for p, n in sorted(f.source_links.items())], sum(f.source_links.values()))
        section(t["dropped"], [f"- {page(p)}: {n}" for p, n in sorted(f.dropped_statements.items())], sum(f.dropped_statements.values()))
        section(t["deleted"], [f"- {title}" for _, title in f.deleted_pages])
        section(t["recomputed"], [f"- {page(p)}" for p in f.sources_recomputed])
        section(t["index"], [f"- {p}" for p in f.index_fixes])
        section(t["merges"], [f"- {m['loser_title']} → {page(m['winner'])} ({t['ident']}: {m['ident']})" for m in f.merges])
    if not (f and f.total):
        out += ["", t["none"]]

    out += ["", f"## {t['marked']}"]
    contradictions = [m for m in report.marked if m["kind"] == "contradiction"]
    section(t["contradictions"], [f"- {page(m['page'])}: „{_clean(m['text'])}“ ↔ {page(m['with'])} ({t['sources']}: {srcs(m['sources'])})"
                                  for m in contradictions])
    section(t["outdated"], [f"- {page(m['page'])}: „{_clean(m['text'])}“ → {page(m['with'])} ({t['sources']}: {srcs(m['sources'])})"
                            for m in report.marked if m["kind"] == "outdated"])
    section(t["crossrefs"], [f"- {page(c['page'])} → {', '.join(page(x) for x in c['targets'])} ({srcs(c['sources'])})"
                             for c in report.crossrefs])
    if not report.marked and not report.crossrefs:
        out += ["", t["none"]]

    out += ["", f"## {t['review']}"]
    items = []
    for a, b in report.suspects:
        items += [f"- {page(a['id'])} ↔ {page(b['id'])}",
                  f"  - {page(a['id'])}: {srcs(a['sources'])}", f"  - {page(b['id'])}: {srcs(b['sources'])}"]
    section(t["suspects"], items, len(report.suspects) + report.suspects_more)
    if report.suspects_more:
        out.append(f"- … {report.suspects_more} {t['more']}")
    section(t["orphans"], [f"- {page(p)}" for p in report.orphans])
    section(t["broken"], [f"- `{path}`: {_clean(reason)}" for path, reason in report.broken])
    section(t["sourceless"], [f"- {page(pid)}: {n} {t['statements']}" for pid, _, n in report.sourceless])
    section(t["rejected"], [f"- {t['group']}: {', '.join(title for _, title in r['pages'])}; {t['reason']}: {_clean(r['reason'], 300)}"
                            for r in report.rejected])
    if not (report.suspects or report.orphans or report.broken or report.sourceless or report.rejected):
        out += ["", t["none"]]
    return "\n".join(out) + "\n"
