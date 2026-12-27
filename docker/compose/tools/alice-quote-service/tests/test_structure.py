"""Source / configuration checks (AK-20, AK-23)."""
import re
from pathlib import Path

SERVICE = Path(__file__).resolve().parents[1]
REPO = SERVICE.parents[3]
PROVIDER_TERMS = re.compile(r"ing\.de|wertpapiere|component-api|instrument-header|currencySign|priceChangeDate"
                            r"|includeAvailableExchanges|charts/shm|changeAbsolute|exchangeName", re.I)


def test_provider_specifics_only_in_provider_module():  # AK-20
    offenders = [str(p.relative_to(SERVICE)) for p in (SERVICE / "app").rglob("*.py")
                 if p.name != "ing.py" and PROVIDER_TERMS.search(p.read_text())]
    assert offenders == []


def test_compose_internal_only():  # AK-23
    text = (SERVICE / "compose.yml").read_text()
    assert not re.search(r"^\s*ports:", text, re.M) and "frontend" not in re.sub(r"#.*", "", text)
    nginx = "".join(p.read_text(errors="ignore") for p in (REPO / "docker/compose/infra/nginx").rglob("*.conf"))
    assert "alice-quote-service" not in nginx and "8028" not in nginx


def test_in_makefile_stacks():  # AK-25
    assert "tools/alice-quote-service" in (REPO / "docker/compose/scripts/Makefile").read_text()
