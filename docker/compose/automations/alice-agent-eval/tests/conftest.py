import json
import os

import httpx
import pytest

HERE = os.path.dirname(__file__)
EXAMPLE_CATALOG = os.path.join(HERE, "..", "corpus", "catalog.example.json")


@pytest.fixture
def example_catalog_path():
    return EXAMPLE_CATALOG


def mock_client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def sse(*events) -> bytes:
    lines = []
    for e in events:
        lines.append("data: " + (e if isinstance(e, str) else json.dumps(e, ensure_ascii=False)) + "\n\n")
    return "".join(lines).encode()
