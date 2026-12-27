"""Interface of a price provider module. Raises UnknownIsin / ProviderUnavailable."""
from __future__ import annotations

from typing import Protocol

from ..models import Quote, Series, Venue


class Provider(Protocol):
    name: str

    async def current(self, isin: str) -> Quote:
        """Current price; price/currency may be None when the provider did not deliver them."""

    async def series(self, isin: str, venue: Venue | None = None) -> Series:
        """All daily prices with the currency (None if it cannot be determined).
        venue None: the provider's default venue."""

    # Optional: providers with a single price series simply do not define it.
    # async def venues(self, isin: str) -> list[Venue]:
    #     """All venues in the provider's order (including the default one)."""
