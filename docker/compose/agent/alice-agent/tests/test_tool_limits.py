"""PROJ-183 AK-25/26: every own tool keeps the result limit itself (proof test in its service) or is on the exception
list with a reason. A new tool without either fails here and is named."""
from pathlib import Path

from tests.test_agent_core import real_tools

COMPOSE = Path(__file__).resolve().parents[3]  # docker/compose

SEARCH = ("tools/alice-search-tools/tests/test_limit.py", "test_limit_")
WIKI = ("communication/alice-wiki-view/tests/test_wiki_tools.py", "test_limit_wiki_")

# tool -> (test file below docker/compose, test name that proves its largest result fits)
LIMIT_PROOFS = {
    "search_documents": (SEARCH[0], "test_limit_search_documents"),
    "search_emails": (SEARCH[0], "test_limit_search_emails"),
    "search_images": (SEARCH[0], "test_limit_search_images"),
    "get_source_details": (SEARCH[0], "test_limit_get_source_details"),
    "query_bookings": (SEARCH[0], "test_limit_query_bookings"),
    "query_statements": (SEARCH[0], "test_limit_query_statements"),
    "query_invoices": (SEARCH[0], "test_limit_query_invoices"),
    "query_contracts": (SEARCH[0], "test_limit_query_contracts"),
    "query_securities": (SEARCH[0], "test_limit_query_securities"),
    "query_documents": (SEARCH[0], "test_limit_query_documents"),
    "wiki_search": (WIKI[0], "test_limit_wiki_search"),
    "wiki_read_page": (WIKI[0], "test_limit_wiki_read_page"),
}

# tool -> reason. Only tools whose results are small by nature; for them the cut in alice-agent stays the fallback.
EXEMPT = {
    "remember": "Gedächtnis: returns only the stored key",
    "recall": "Gedächtnis: at most `limit` short facts",
    "home_assistant": "HA-Steuerung: short confirmation per command",
}


def test_every_own_tool_has_a_limit_proof_or_an_exemption():
    names = real_tools.REGISTRY.names()
    missing = sorted(n for n in names if n not in LIMIT_PROOFS and n not in EXEMPT)
    assert not missing, (f"Tool(s) {missing} without limit proof or exemption: keep TOOL_RESULT_MAX_CHARS in the "
                         "tool itself (cut texts first, then whole entries) and add a test_limit_* test, see "
                         ".claude/rules/backend.md")


def test_proofs_exist_and_exemptions_are_justified():
    for tool, (path, test) in LIMIT_PROOFS.items():
        source = (COMPOSE / path).read_text()
        assert f"def {test}(" in source, f"proof test {test} for {tool} not found in {path}"
    assert all(reason.strip() for reason in EXEMPT.values())
    assert not set(EXEMPT) & set(LIMIT_PROOFS)


def test_stale_entries_are_removed():
    names = real_tools.REGISTRY.names()
    assert not (set(LIMIT_PROOFS) | set(EXEMPT)) - names, "entry for a tool that is no longer registered"
