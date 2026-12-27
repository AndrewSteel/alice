"""Provider selection by QUOTE_PROVIDER."""
import os

from .base import Provider


def create_provider() -> Provider:
    name = os.environ.get("QUOTE_PROVIDER", "ing")
    if name == "ing":
        from .ing import IngProvider
        return IngProvider(base_url=os.environ.get("QUOTE_PROVIDER_BASE_URL") or None)
    raise RuntimeError(f"unknown QUOTE_PROVIDER: {name}")
