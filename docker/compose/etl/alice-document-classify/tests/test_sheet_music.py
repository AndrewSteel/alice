"""PROJ-181: recognised sheet music is classified without the LLM (AK-6, AK-7, AK-8, AK-10)."""
from .conftest import frontmatter

SHEET = {"detected": True, "model": "vision-x", "title": "Im Abendrot", "composer": "Franz Schubert"}


async def test_title_type_tags_summary(classifier, gateway):  # AK-6
    out = await classifier.run({**frontmatter(), "sheet_music": SHEET}, "## Erkannte Angaben")
    assert gateway.requests == []  # no LLM call
    assert out["title"].endswith(" Notenblatt Im Abendrot – Franz Schubert") and out["title"][:4].isdigit()
    assert out["type"] == "Document"
    f = out["fields"]
    assert f["tags"] == ["Noten", "Franz Schubert"]
    assert f["sender"] is None and f["recipient"] is None and f["document_date"] is None
    assert "Im Abendrot" in out["summary"] and "Franz Schubert" in out["summary"]


async def test_performer_and_fallbacks(classifier):  # AK-7, AK-8
    out = await classifier.run({**frontmatter(), "sheet_music": {"detected": True, "title": "T", "performer": "Duo X"}}, "")
    assert out["title"].endswith("Notenblatt T – Duo X")
    out = await classifier.run({**frontmatter(), "sheet_music": {"detected": True, "title": "T"}}, "")
    assert out["title"].endswith("Notenblatt T")
    fm = {**frontmatter(), "locations": [{"path": "/x/Scan_0012.pdf"}], "sheet_music": {"detected": True}}
    out = await classifier.run(fm, "")
    assert out["title"].endswith("Notenblatt Scan_0012")


async def test_hand_type_stays(classifier):  # AK-10 (the register protects title and tags in `manual`)
    out = await classifier.run({**frontmatter(), "manual": ["type"], "sheet_music": SHEET}, "")
    assert "type" not in out


async def test_other_documents_unchanged(classifier, gateway):  # AK-5
    gateway.push("classify", {"type": "Document", "confidence": 0.9})
    gateway.push("extract", {"title": "Brief", "summary": "Ein Brief.", "fields": {}})
    out = await classifier.run({**frontmatter(), "sheet_music": None}, "Text")
    assert out["title"].endswith("Brief") and len(gateway.requests) == 2
