"""Configuration checks (AK-33, AK-34)."""
import re
from pathlib import Path

SERVICE = Path(__file__).resolve().parents[1]
REPO = SERVICE.parents[3]


def test_in_makefile_stacks():  # AK-34
    assert "tools/alice-finance-api" in (REPO / "docker/compose/scripts/Makefile").read_text()


def test_nginx_route_and_cors():  # AK-33
    conf = (REPO / "docker/compose/infra/nginx/conf.d/alice.conf").read_text()
    m = re.search(r"location \^~ /api/finance/ \{.*?\n  \}", conf, re.S)
    assert m and "proxy_pass http://alice-finance-api:8029" in m.group(0)
    assert "Access-Control-Allow-Origin $cors_origin" in m.group(0) and "GET, OPTIONS" in m.group(0)
    assert "/api/webhook/" not in conf  # PROJ-142: n8n routes are gone, the finance route stays


def test_service_never_writes():  # AK-32
    code = "".join(p.read_text() for p in (SERVICE / "app").glob("*.py")).upper()
    assert not re.search(r"\b(INSERT INTO|UPDATE ALICE|DELETE FROM|ALTER TABLE|DROP TABLE)\b", code)
