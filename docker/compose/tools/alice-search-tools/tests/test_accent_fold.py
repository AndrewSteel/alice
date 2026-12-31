"""PROJ-185: one spelling rule for all archive searches (fold.py), tested with the shared cases of
tests/fold_cases.json, then through the filters of the search tools (fake index, throwaway PostgreSQL)."""
import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app import fold as F
from app.weaviate import like_words
from tests.conftest import matches
from tests.test_search import add_doc, add_mail

ROOT = Path(__file__).resolve().parents[5]
CASES = json.loads((ROOT / "tests" / "fold_cases.json").read_text())


def found(typed: str, stored: str) -> bool:
    """Does a filter on `typed` find a property holding `stored` (what the migration/writer would store)?"""
    obj = {"x_fold": F.index_text(stored), "x": stored}
    return matches(obj, like_words("x", typed, legacy=False))


@pytest.mark.parametrize("typed,stored", CASES["match"])
def test_rule_matches(typed, stored):
    assert found(typed, stored)


@pytest.mark.parametrize("typed,stored", CASES["no_match"])
def test_rule_does_not_match(typed, stored):
    assert not found(typed, stored)


def test_service_copies_are_identical():
    """The rule exists once per service; all copies must stay the same file."""
    copies = [ROOT / "docker/compose/etl/alice-rag-index/app/fold.py",
              ROOT / "docker/compose/communication/alice-wiki-view/app/fold.py",
              ROOT / "scripts/accent_fold.py"]
    here = (ROOT / "docker/compose/tools/alice-search-tools/app/fold.py").read_text()
    for c in copies:
        assert c.read_text() == here, f"{c} differs from alice-search-tools/app/fold.py"


def test_multi_word_each_word_in_any_spelling():
    """EC-5"""
    assert found("Las Palmas Canaria", "Las Palmas de Gran Canaria")
    assert found("Muller Hansel", "Hänsel Müller")
    assert not found("Las Vegas", "Las Palmas")


def test_wildcards_stay_literal_words():
    """EC-3: %, _ and * are no wildcards (the tokenizer drops them)."""
    assert F.words("50%_off*") == ["50", "_off"] or F.words("50%_off*")


def test_non_latin_text_is_kept():
    """EC-2"""
    assert F.index_text("北京 Müller") == "北京 muller mueller"
    assert F.base("北京") == "北京"


def test_query_text_keeps_typed_spelling_first():
    assert F.query_text("Schön") == "schön schon schoen"
    assert F.typed_boost("schön", "ein schön Tag") == 1.0 and F.typed_boost("schön", "ein schon Tag") == 0.0


# ---------------------------------------------------------------- images (AK-1, AK-2, AK-13, AK-19)
async def add_image(weaviate, sid, **meta):
    weaviate.add("image", sid, f"Bild {sid}\nOrt: {meta.get('city', '')}", ["Strand und Meer"], title=f"Bild {sid}", **meta)


async def test_location_filter_finds_both_spellings_with_same_total(app, data, weaviate, user):
    for sid in ("img000000001", "img000000002", "img000000003"):
        await data.source(sid, "image")
    await add_image(weaviate, "img000000001", city="Mogán", country="España")
    await add_image(weaviate, "img000000002", city="Mogan", district="Puerto")
    await add_image(weaviate, "img000000003", city="Écija de São Tomé")
    a = await app.call("search_images", user, {"location": "Mogan"})
    b = await app.call("search_images", user, {"location": "Mogán"})
    assert sorted(r["source_id"] for r in a["results"]) == sorted(r["source_id"] for r in b["results"]) \
        == ["img000000001", "img000000002"]
    assert a["total"] == b["total"] == 2
    assert {r["city"] for r in a["results"]} == {"Mogán", "Mogan"}            # AK-13: original spelling
    r = await app.call("search_images", user, {"location": "Ecija de Sao Tome"})
    assert [x["source_id"] for x in r["results"]] == ["img000000003"]          # AK-2
    r = await app.call("search_images", user, {"location": "Espana"})
    assert [x["source_id"] for x in r["results"]] == ["img000000001"]          # country


async def test_legacy_flag_keeps_unmigrated_chunks_findable(app, data, weaviate, user, settings):
    """AK-16: a chunk without `_fold` property (migration not there yet) is still found as before."""
    await data.source("img000000004", "image")
    weaviate.unfolded.add("city")
    await add_image(weaviate, "img000000004", city="Mogán")
    r = await app.call("search_images", user, {"location": "Mogán"})
    assert [x["source_id"] for x in r["results"]] == ["img000000004"]
    settings.accent_legacy = False
    r = await app.call("search_images", user, {"location": "Mogán"})
    assert r["results"] == []     # only the folded property counts once the legacy mode is off


# ---------------------------------------------------------------- documents (AK-3, AK-5.. )
async def test_document_filters_with_and_without_query(app, data, weaviate, user):
    await add_doc(data, weaviate, "doc000000001", "Brief A", ["Hallo Welt"], sender="Müller", recipient="Anna", tags=["Café"])
    await add_doc(data, weaviate, "doc000000002", "Brief B", ["Hallo Welt"], sender="Mueller", recipient="Anna")
    await add_doc(data, weaviate, "doc000000003", "Brief C", ["Hallo Welt"], sender="Muller", recipient="Anna")
    expect = {"Müller": {"doc000000001", "doc000000002", "doc000000003"},
              "Mueller": {"doc000000001", "doc000000002"},
              "Muller": {"doc000000001", "doc000000003"}}
    for typed, ids in expect.items():
        listed = await app.call("search_documents", user, {"sender": typed})          # PostgreSQL list
        searched = await app.call("search_documents", user, {"sender": typed, "query": "Hallo"})  # index
        assert {r["source_id"] for r in listed["results"]} == ids, typed
        assert {r["source_id"] for r in searched["results"]} == ids, typed
        assert listed["total"] == len(ids)
        assert {r["sender"] for r in listed["results"]} == {"Müller", "Mueller", "Muller"} & {
            {"doc000000001": "Müller", "doc000000002": "Mueller", "doc000000003": "Muller"}[i] for i in ids}
    for args in ({"tags": ["Cafe"]}, {"tags": ["Cafe"], "query": "Hallo"}):
        r = await app.call("search_documents", user, args)
        assert [x["source_id"] for x in r["results"]] == ["doc000000001"]


# ---------------------------------------------------------------- mails (AK-4, AK-5, EC-6)
async def test_mail_sender_and_recipient_filters(app, data, weaviate, user):
    await add_mail(data, weaviate, "mai000000001", "Hallo", ["Text eins"], sender=("Hans Müller", "h@x.de"),
                   to=(("Anna Böhm", "anna@x.de"),), cc=(("Anna Boehm", "ab@x.de"),))
    await add_mail(data, weaviate, "mai000000002", "Hallo", ["Text zwei"], sender=("Hans Mueller", "hm@x.de"))
    await add_mail(data, weaviate, "mai000000003", "Hallo", ["Text drei"], sender=("Hans Muller", "hmm@x.de"))
    for typed, ids in {"Mueller": {"mai000000001", "mai000000002"}, "Muller": {"mai000000001", "mai000000003"},
                       "Müller": {"mai000000001", "mai000000002", "mai000000003"}}.items():
        r = await app.call("search_emails", user, {"sender": typed})
        assert {x["source_id"] for x in r["results"]} == ids, typed
        assert r["count"] == len(ids)                                              # EC-6: once each
    r = await app.call("search_emails", user, {"recipient": "Boehm"})
    assert [x["source_id"] for x in r["results"]] == ["mai000000001"]
    names = {m["name"] for m in r["results"][0]["to_matched"]}
    assert "Anna Boehm" in names                                                  # AK-5
    r = await app.call("search_emails", user, {"recipient": "Bohm", "query": "Text"})
    assert {m["name"] for m in r["results"][0]["to_matched"]} == {"Anna Böhm"}


async def test_forwarded_mail_found_by_original_sender_in_other_spelling(app, data, weaviate, user):
    await add_mail(data, weaviate, "mai000000004", "Fwd: Rechnung", ["Von: Frau Müller <m@x.de>"], sender=("Anna", "a@x.de"))
    r = await app.call("search_emails", user, {"sender": "Mueller", "query": "Frau"})
    assert [x["source_id"] for x in r["results"]] == ["mai000000004"]


# ---------------------------------------------------------------- text search (AK-6, AK-7)
async def test_text_search_finds_both_spellings_and_typed_first(app, data, weaviate, user):
    await add_doc(data, weaviate, "doc000000011", "Urlaub", ["Wir fahren nach Peñíscola im Sommer"])
    await add_doc(data, weaviate, "doc000000012", "Fest", ["Es war eine schon Feier"])
    await add_doc(data, weaviate, "doc000000013", "Fest 2", ["Es war eine schön Feier"])
    assert [r["source_id"] for r in (await app.call("search_documents", user, {"query": "Peniscola"}))["results"]] == ["doc000000011"]
    assert [r["source_id"] for r in (await app.call("search_documents", user, {"query": "Peñíscola"}))["results"]] == ["doc000000011"]
    r = await app.call("search_documents", user, {"query": "Feier schön"})
    assert [x["source_id"] for x in r["results"]][:2] == ["doc000000013", "doc000000012"]
    r = await app.call("search_documents", user, {"query": "Feier schon"})
    assert [x["source_id"] for x in r["results"]][:2] == ["doc000000012", "doc000000013"]


async def test_gast_and_deleted_unchanged(app, data, weaviate, user):
    """AK-14: spam/deleted sources stay out; the filter changes nothing there."""
    await data.source("img000000009", "image", deleted=True)
    await add_image(weaviate, "img000000009", city="Mogán")
    r = await app.call("search_images", user, {"location": "Mogan"})
    assert r["results"] == []


# ---------------------------------------------------------------- structured (AK-8, AK-9)
async def test_sum_over_all_spellings_counts_both_documents(app, data, user):
    await data.invoice("inv000000001", "R1", date(2024, 3, 1), Decimal("100.00"), sender="Müller")
    await data.invoice("inv000000002", "R2", date(2024, 4, 1), Decimal("50.00"), sender="Mueller")
    await data.invoice("inv000000003", "R3", date(2024, 5, 1), Decimal("7.00"), sender="Muller")
    for typed in ("Müller",):
        r = await app.call("query_invoices", user, {"mode": "summary", "sender": typed})
        assert r["totals"][0]["sum"] == "157.00" and r["totals"][0]["count"] == 3
    for typed in ("Mueller",):
        r = await app.call("query_invoices", user, {"mode": "summary", "sender": typed})
        assert (r["totals"][0]["sum"], r["totals"][0]["count"]) == ("150.00", 2)
        assert {e["source_id"] for e in r["evidence"]} == {"inv000000001", "inv000000002"}
    r = await app.call("query_invoices", user, {"mode": "summary", "group_by": "sender", "sender": "Müller"})
    assert {g["group"] for g in r["groups"]} == {"Müller", "Mueller", "Muller"}   # groups are not merged


async def test_structured_text_filters(app, data, user):
    await data.statement("sta000000001", "DE001", date(2024, 1, 1), date(2024, 1, 31), 1, 2, bank="Crédit Agricole",
                         txs=[(date(2024, 1, 5), "Müller GmbH", "Zahlung für Café", -10)])
    await data.contract("con000000001", "Strom", "Städtische Werke", date(2023, 1, 1), None, 10)
    await data.invoice("inv000000001", "R1", date(2024, 3, 1), Decimal("19.00"), [("Café-Gutschein", 19)], sender="X")
    r = await app.call("query_bookings", user, {"counterparty": "Mueller"})
    assert r["count"] == 1
    r = await app.call("query_bookings", user, {"counterparty": "Muller", "purpose": "Cafe"})
    assert r["count"] == 1
    r = await app.call("query_statements", user, {"bank": "Credit Agricole"})
    assert [x["source_id"] for x in r["results"]] == ["sta000000001"]
    r = await app.call("query_contracts", user, {"partner": "Staedtische"})
    assert [c["source_id"] for c in r["results"]] == ["con000000001"]
    r = await app.call("query_contracts", user, {"partner": "Stadtische"})
    assert [c["source_id"] for c in r["results"]] == ["con000000001"]
    r = await app.call("query_invoices", user, {"item": "Cafe"})
    assert [i["source_id"] for i in r["results"]] == ["inv000000001"]


async def test_percent_and_underscore_stay_literal(app, data, user):
    """EC-3"""
    await data.invoice("inv000000001", "R1", date(2024, 3, 1), Decimal("1.00"), sender="100% Müller")
    await data.invoice("inv000000002", "R2", date(2024, 3, 2), Decimal("1.00"), sender="1000 Muller")
    r = await app.call("query_invoices", user, {"sender": "100%"})
    assert [i["source_id"] for i in r["results"]] == ["inv000000001"]
    r = await app.call("query_invoices", user, {"sender": "_"})
    assert r["results"] == []


async def test_sql_function_matches_python_rule(pool):
    """The SQL side (alice.fold_search) holds the spellings the Python side looks for."""
    for stored in ["Müller", "Mueller", "Muller", "Écija de São Tomé", "Straße", "Łódź", "Søren", "Cafe\u0301"]:
        sql = await pool.fetchval("SELECT alice.fold_search($1)", stored)
        for typed in [stored, F.base(stored), F.expanded(stored)]:
            assert any(f in sql for f in F.forms(typed)), (stored, typed, sql)
    assert await pool.fetchval("SELECT alice.fold_search(NULL)") is None
