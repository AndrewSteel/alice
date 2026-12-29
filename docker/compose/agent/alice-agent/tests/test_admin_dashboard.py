"""Unit tests for app/admin_dashboard.py (PROJ-77 QA)."""
# conftest.py sets up the stubs; admin_dashboard can be imported normally after that.
from app.admin_dashboard import (  # noqa: E402
    _shape_weaviate_schemas,
)


# ---------------------------------------------------------------------------
# Weaviate schema shaping (AC-C1, AC-C4)
# ---------------------------------------------------------------------------
def test_shapes_schemas_with_counts():
    classes = ["Invoice", "AliceMemory"]
    aggregate = {
        "Invoice": [{"meta": {"count": 42}}],
        "AliceMemory": [{"meta": {"count": 7}}],
    }
    result = _shape_weaviate_schemas(classes, aggregate)
    assert result == [
        {"name": "Invoice", "count": 42},
        {"name": "AliceMemory", "count": 7},
    ]


def test_shapes_schemas_missing_aggregate_entry_as_zero():
    result = _shape_weaviate_schemas(["Empty"], {})
    assert result == [{"name": "Empty", "count": 0}]


def test_shapes_no_classes_as_empty_list():
    assert _shape_weaviate_schemas([], {}) == []


# ---------------------------------------------------------------------------
# PROJ-142: removed endpoints answer 404, no N8N_* settings are read
# ---------------------------------------------------------------------------
def test_removed_dashboard_routes_are_gone():
    import re
    from pathlib import Path

    main_src = (Path(__file__).parent.parent / "app" / "main.py").read_text()
    routes = re.findall(r'@app\.(?:get|post|put|delete)\("([^"]+)"', main_src)
    assert not [r for r in routes if r.startswith("/admin/n8n") or r.startswith("/admin/dms")]
    assert "/admin/weaviate/schemas" in routes


def test_no_n8n_settings_in_the_service():
    from pathlib import Path

    root = Path(__file__).parent.parent
    for f in list((root / "app").glob("*.py")) + [root / ".env.example"]:
        assert "N8N_" not in f.read_text(), f
