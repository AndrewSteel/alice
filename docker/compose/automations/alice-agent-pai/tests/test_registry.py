import json

from app import registry


def test_registry_is_declarative_and_complete():
    specs = registry.load_registry()
    names = {s["name"] for s in specs}
    assert {"search_documents", "search_emails", "search_images", "get_source_details", "query_bookings",
            "query_statements", "query_invoices", "query_contracts", "query_securities", "query_documents",
            "wiki_search", "wiki_read_page", "calendar_list_events"} == names
    for s in specs:
        assert s["request"] in ("user", "calendar") and s["parameters"]["type"] == "object"
