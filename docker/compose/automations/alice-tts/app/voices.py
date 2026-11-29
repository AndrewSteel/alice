"""
Voice registry — one loaded Phonon instance per language.

Phonon fixes the text normalisation (numbers, abbreviations, symbols) per
instance, so each language gets its own instance of the same multilingual
model, paired with the voice configured for that language.

Selection rules (PROJ-144):
  - a language with a loaded instance → that instance and its voice
  - any other language (not spoken by the model, no voice configured,
    configured voice not found) → the German instance and voice; the
    fallback is logged
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Callable, Protocol

from .config import FALLBACK_LANGUAGE

logger = logging.getLogger("alice-tts.voices")

# Short warm-up sentence per language: verifies the voice and downloads a
# catalog voice at startup, so the first real answer does not wait for it.
_WARMUP_TEXT = {"de": "Hallo.", "en": "Hello.", "fr": "Bonjour.", "es": "Hola.", "pt": "Olá."}


class Engine(Protocol):
    """The part of ptts.TTS the service uses."""

    @property
    def sample_rate(self) -> int: ...
    @property
    def languages(self) -> list[str]: ...
    def synth(self, text: str, *, voice: str | None = None) -> Any: ...
    def stream(self, text: str, *, voice: str | None = None) -> Any: ...


EngineFactory = Callable[[str], Engine]


class StartupError(Exception):
    """The German voice cannot be loaded — the service cannot work at all."""


@dataclass(frozen=True)
class Voice:
    language: str
    engine: Engine
    voice: str | None  # None = the model's default voice

    @property
    def label(self) -> str:
        return self.voice or "default"


def ptts_factory(model: str, quant: str) -> EngineFactory:
    """Engine factory backed by the real Phonon runtime (CPU)."""

    def make(language: str) -> Engine:
        import ptts  # noqa: PLC0415 — keeps tests free of the native runtime

        return ptts.TTS(model, device="cpu", quant=quant, lang=language)

    return make


class VoiceRegistry:
    def __init__(self, voices: dict[str, Voice]) -> None:
        if FALLBACK_LANGUAGE not in voices:
            raise StartupError("German voice missing")
        self._voices = voices

    @classmethod
    def load(cls, configured: dict[str, str], factory: EngineFactory) -> "VoiceRegistry":
        """
        Load one instance per configured language. Raises StartupError when
        the German instance or voice cannot be loaded; other languages that
        fail are logged and left to the German fallback.
        """
        voices: dict[str, Voice] = {}
        try:
            de = _load_voice(FALLBACK_LANGUAGE, configured.get(FALLBACK_LANGUAGE, ""), factory)
        except Exception as exc:  # noqa: BLE001 — any load error stops the service
            raise StartupError(f"German voice could not be loaded: {exc}") from exc
        voices[FALLBACK_LANGUAGE] = de
        model_languages = set(de.engine.languages or [])

        for code, name in sorted(configured.items()):
            if code == FALLBACK_LANGUAGE:
                continue
            if model_languages and code not in model_languages:
                logger.error(
                    "Language %r is not spoken by the model (model languages: %s) — "
                    "it will use the German voice",
                    code, ", ".join(sorted(model_languages)),
                )
                continue
            try:
                voices[code] = _load_voice(code, name, factory)
            except Exception as exc:  # noqa: BLE001 — fall back to German
                logger.error(
                    "Voice %r for language %r could not be loaded (%s) — "
                    "it will use the German voice",
                    name, code, exc,
                )
        return cls(voices)

    @property
    def languages(self) -> list[str]:
        return sorted(self._voices)

    def describe(self) -> dict[str, str]:
        return {code: v.label for code, v in sorted(self._voices.items())}

    def select(self, language: str | None) -> Voice:
        """Return the voice for `language`, or the German voice (logged) if none."""
        code = (language or FALLBACK_LANGUAGE).strip().lower() or FALLBACK_LANGUAGE
        voice = self._voices.get(code)
        if voice is not None:
            return voice
        logger.warning(
            "No voice for language %r (not spoken by the model or no voice configured) — "
            "falling back to the German voice",
            code,
        )
        return self._voices[FALLBACK_LANGUAGE]


def _load_voice(language: str, name: str, factory: EngineFactory) -> Voice:
    engine = factory(language)
    voice = name or None
    # Raises LookupError for an unknown voice; downloads a catalog voice.
    engine.synth(_WARMUP_TEXT.get(language, "Hallo."), voice=voice)
    logger.info(
        "Loaded language %r with voice %r (%d Hz)",
        language, voice or "default", engine.sample_rate,
    )
    return Voice(language=language, engine=engine, voice=voice)
