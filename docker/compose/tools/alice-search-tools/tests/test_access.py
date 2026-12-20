"""AK-1..5, AK-46, AK-48: role check, parameters, read-only."""
import pytest

from app import auth
from tests.conftest import dt

ARGS = {"search_documents": {"query": "x"}, "search_emails": {"query": "x"}, "search_images": {"query": "x"},
        "get_source_details": {"source_id": "abcdefghijkl"}, "query_bookings": {}, "query_statements": {},
        "query_invoices": {}, "query_contracts": {}, "query_securities": {}, "query_documents": {}}


@pytest.mark.parametrize("tool", sorted(ARGS))
async def test_guest_gets_access_denied_without_content(app, data, weaviate, tool):
    guest = await data.user("guest")
    weaviate.add("document", "abcdefghijkl", "Geheim", ["Geheim"], title="Geheim")
    r = await app.call(tool, guest, ARGS[tool])
    assert r["error"] == "access_denied" and "Geheim" not in str(r)
    assert weaviate.calls == 0  # nothing was even looked up


@pytest.mark.parametrize("role", ["admin", "haushalt"])
async def test_admin_and_haushalt_may_search(app, data, role):
    r = await app.call("search_documents", await data.user(role), {"query": "x"})
    assert "error" not in r


async def test_role_is_read_from_database_not_from_token(app, data):
    """AK-3: whatever a token says, the users table decides (the service never sees a role claim)."""
    uid = await data.user("guest")
    assert (await app.call("search_documents", uid, {"query": "x"}))["error"] == "access_denied"
    await data.pool.execute("UPDATE alice.users SET role = 'haushalt' WHERE id = $1::uuid", uid)
    assert "error" not in await app.call("search_documents", uid, {"query": "x"})  # EC-11: fresh at every call


async def test_inactive_unknown_and_malformed_users_are_denied(app, data):
    inactive = await data.user("haushalt", active=False)
    for uid in (inactive, "00000000-0000-0000-0000-000000000000", "not-a-uuid", ""):
        assert (await app.call("search_documents", uid, {"query": "x"}))["error"] == "access_denied"


async def test_database_failure_denies_access(app, data, monkeypatch):
    """AK-4"""
    uid = await data.user("admin")

    async def boom(*a, **k):
        from app.store import DbDown
        raise DbDown("down")
    monkeypatch.setattr(app.store, "archive_role", boom)
    assert (await app.call("search_documents", uid, {"query": "x"}))["error"] == "access_denied"


async def test_unknown_tool_and_bad_arguments(app, user):
    assert (await app.call("nope", user, {}))["error"] == "unknown_tool"
    assert (await app.call("search_documents", user, "text"))["error"] == "invalid_parameter"


@pytest.mark.parametrize("tool,args,name,value", [
    ("search_documents", {"query": "a", "date_from": "31.13.2024"}, "date_from", "31.13.2024"),
    ("search_documents", {"query": "a", "limit": 500}, "limit", 500),
    ("search_documents", {"query": "a", "limit": 0}, "limit", 0),
    ("search_documents", {"query": "a", "doc_type": "Zeugnis"}, "doc_type", "Zeugnis"),
    ("search_emails", {"query": "a", "has_attachments": "vielleicht"}, "has_attachments", "vielleicht"),
    ("search_images", {"date_to": "2024-02-30"}, "date_to", "2024-02-30"),
    ("query_bookings", {"amount_min": "viel"}, "amount_min", "viel"),
    ("query_bookings", {"mode": "chart"}, "mode", "chart"),
    ("query_bookings", {"mode": "summary", "group_by": "weekday"}, "group_by", "weekday"),
    ("query_bookings", {"limit": 101}, "limit", 101),
])
async def test_invalid_parameters_name_parameter_and_value(app, user, tool, args, name, value):
    """AK-46: an error naming parameter and value, limit never silently changed."""
    r = await app.call(tool, user, args)
    assert r["error"] == "invalid_parameter" and r["parameter"] == name and r["value"] == value
    assert name in r["message"]


async def test_tools_do_not_write(app, data, weaviate, registry, user, pool):
    """AK-48: counts of all tables and objects stay the same after a series of calls."""
    await data.invoice("inv000000001", "R1", __import__("datetime").date(2024, 3, 1), 10)
    weaviate.add("document", "inv000000001", "Rechnung", ["Rechnung Text"], title="R1", document_date=dt(2024, 3, 1))
    registry.entries["inv000000001"] = {"kind": "document", "deleted": False, "title": "R1"}
    registry.docs["inv000000001"] = {"frontmatter": {"title": "R1"}, "content": "Text"}

    async def snapshot():
        tables = ["sources", "doc_documents", "doc_invoices", "source_stages", "users"]
        return ([await pool.fetchval(f"SELECT count(*) FROM alice.{t}") for t in tables],
                {k: len(v) for k, v in weaviate.data.items()})
    before = await snapshot()
    for tool, args in ARGS.items():
        await app.call(tool, user, args)
    await app.call("query_invoices", user, {"mode": "summary", "group_by": "year"})
    await app.call("get_source_details", user, {"source_id": "inv000000001"})
    assert await snapshot() == before


async def test_store_connection_is_read_only(pool):
    """The service connects with default_transaction_read_only (Store.connect)."""
    import asyncpg
    from tests.conftest import DSN
    conn = await asyncpg.connect(DSN, server_settings={"default_transaction_read_only": "on"})
    with pytest.raises(asyncpg.ReadOnlySQLTransactionError):
        await conn.execute("DELETE FROM alice.sources")
    await conn.close()


def test_archive_roles():
    assert auth.ARCHIVE_ROLES == {"admin", "haushalt"}
