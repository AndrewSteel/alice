"""Background loading with retry (EC-1)."""
import logging

from app import main
from app.server import RegistryHolder
from app.voices import StartupError


async def test_load_retries_until_ready(monkeypatch, registry, caplog):
    attempts = []

    def _load():
        attempts.append(1)
        if len(attempts) < 3:
            raise StartupError("German voice could not be loaded: Authentication required")
        return registry

    monkeypatch.setattr(main, "load_registry", _load)
    holder = RegistryHolder()
    with caplog.at_level(logging.ERROR, logger="alice-tts"):
        await main.load_until_ready(holder, retry_seconds=0)
    assert holder.registry is registry and holder.error is None
    assert len(attempts) == 3
    assert "Check HF_TOKEN" in caplog.text


async def test_error_kept_while_failing(monkeypatch):
    holder = RegistryHolder()

    def _load():
        raise StartupError("no network")

    monkeypatch.setattr(main, "load_registry", _load)

    async def _stop(_seconds):
        raise RuntimeError("stop")

    monkeypatch.setattr(main.asyncio, "sleep", _stop)
    try:
        await main.load_until_ready(holder, retry_seconds=0)
    except RuntimeError:
        pass
    assert holder.registry is None and holder.error == "no network"
