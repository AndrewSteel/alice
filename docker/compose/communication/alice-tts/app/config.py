"""
Configuration for alice-tts — all values come from environment variables
(see .env.example). Read at startup: a change needs a container recreate.
"""
from __future__ import annotations

import os
import re
from typing import Mapping

DEFAULT_MODEL = "hf://gradium/phonon-40m-multilingual@1537ce46c64f42903e0d608b132ccb073dac46d2"

# German is always loaded: it speaks the fixed system texts and is the
# fallback for every language without a voice.
FALLBACK_LANGUAGE = "de"

_VOICE_VAR = re.compile(r"^TTS_VOICE_([A-Z]{2,3})$")


def _get(name: str, default: str) -> str:
    return os.environ.get(name, default).strip() or default


TTS_MODEL = _get("TTS_MODEL", DEFAULT_MODEL)
TTS_QUANT = _get("TTS_QUANT", "q8_0")
TTS_PORT = int(_get("TTS_PORT", "10200"))
LOG_LEVEL = _get("LOG_LEVEL", "INFO").upper()


def voices_from_env(env: Mapping[str, str] | None = None) -> dict[str, str]:
    """
    Return the configured voice per language code from TTS_VOICE_<CODE>.

    German is always present (empty string = the model's default voice);
    other languages only when a voice name is set.
    """
    env = os.environ if env is None else env
    voices: dict[str, str] = {FALLBACK_LANGUAGE: ""}
    for name, value in env.items():
        match = _VOICE_VAR.match(name)
        if not match:
            continue
        code = match.group(1).lower()
        voice = value.strip()
        if voice or code == FALLBACK_LANGUAGE:
            voices[code] = voice
    return voices
