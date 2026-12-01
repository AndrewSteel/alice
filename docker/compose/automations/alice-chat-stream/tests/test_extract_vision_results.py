"""Unit tests for _extract_vision_results() in streaming.py (PROJ-54, rewritten for PROJ-128: source ids)."""
# conftest.py sets up the stubs; streaming can be imported normally after that.
from app.streaming import _extract_vision_results  # noqa: E402


def _doc(**overrides):
    base = {"source_id": "abcdefghijkl", "kind": "document", "title": "Rechnung von ACME GmbH",
            "doc_type": "Invoice", "document_date": "2024-01-15", "sender": "ACME GmbH", "recipient": "Familie",
            "tags": ["Büro"], "summary": "Bürobedarf", "page": "7", "page_type": "Seite", "passages": []}
    base.update(overrides)
    return base


def test_document_hit_becomes_card_with_source_id_and_page():
    items = _extract_vision_results({"kind": "document", "results": [_doc()]})
    assert items == [{
        "source_id": "abcdefghijkl", "kind": "document", "document_type": "Invoice",
        "filename": "Rechnung von ACME GmbH", "summary": "Bürobedarf", "page": "7", "page_type": "Seite",
        "metadata": {"invoiceDate": "2024-01-15", "issuer": "ACME GmbH", "recipient": "Familie", "tags": "Büro"},
    }]


def test_no_page_no_page_keys_and_no_weaviate_ids():
    item = _extract_vision_results({"kind": "document", "results": [_doc(page=None, doc_type="Contract")]})[0]
    assert "page" not in item and "uuid" not in item and item["metadata"]["sender"] == "ACME GmbH"


def test_mail_and_image_hits():
    mail = _extract_vision_results({"kind": "email", "results": [{
        "source_id": "mail00000001", "title": "Termin", "from_name": "Anna", "from_address": "a@x.org",
        "date": "2024-05-03T10:00:00+00:00", "category": "important", "summary": "Zahnarzt"}]})[0]
    assert mail["document_type"] == "Email" and mail["metadata"]["fromAddress"] == "Anna"
    assert mail["metadata"]["sentAt"].startswith("2024-05-03") and mail["summary"] == "Zahnarzt"
    img = _extract_vision_results({"kind": "image", "results": [{
        "source_id": "img000000001", "title": "Strand", "description": "Ein Strand", "taken": "2024-07-01T18:00:00+00:00",
        "city": "Rimini", "country": "Italien", "camera": "Canon R6"}]})[0]
    assert img["document_type"] == "Image" and img["summary"] == "Ein Strand"
    assert img["metadata"] == {"date": "2024-07-01T18:00:00+00:00", "location": "Rimini, Italien", "camera_model": "Canon R6"}


def test_other_results_give_no_cards():
    assert _extract_vision_results({"results": [_doc()]}) is None                       # no kind
    assert _extract_vision_results({"kind": "booking", "results": [{"source_id": "a"}]}) is None
    assert _extract_vision_results({"kind": "document", "results": []}) is None
    assert _extract_vision_results({"error": "search_unavailable"}) is None
    assert _extract_vision_results({"kind": "document", "results": [{"title": "ohne id"}]}) is None
