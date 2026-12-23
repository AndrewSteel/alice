"""
Configuration loader for alice-speech-gateway.

All tunables come from environment variables (see .env.example). The
device->user mapping and the interrupt-phrase list are loaded from YAML
files mounted via a Docker volume so they can be changed without a
container rebuild.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Optional

import yaml

logger = logging.getLogger("alice-speech-gateway.config")


@dataclass(frozen=True)
class Device:
    """A configured HA Voice device, keyed by its source IP in device-mapping.yaml.

    user_id removed in PROJ-43 — identity is now determined per-turn by Speaker-ID.
    """

    name: str
    room: str
    # PROJ-103: stable key for voice samples recorded at this device (optional
    # `id` in device-mapping.yaml; defaults to the source IP). Per-device
    # overrides of the speaker decision (None = use the global value).
    id: str = ""
    speaker_threshold: Optional[float] = None
    speaker_min_margin: Optional[float] = None


def _get(name: str, default: str) -> str:
    return os.environ.get(name, default)


# --- JWT ---
JWT_PUBLIC_KEY_PATH = _get("JWT_PUBLIC_KEY_PATH", "")
JWT_ALGORITHM = "RS256"

# --- STT ---
WHISPER_MODEL = _get("WHISPER_MODEL", "large-v3")
WHISPER_DEVICE = _get("WHISPER_DEVICE", "cuda")
# "default" lets CTranslate2 auto-select the best compute type for the GPU.
# On TITAN X (Maxwell): "float16" and "int8_float16" both fail (architecture
# does not support mixed-precision). Use "default" (~7 GB, best accuracy) or
# "int8" (~2 GB, lower accuracy). Set via WHISPER_COMPUTE_TYPE in .env.
WHISPER_COMPUTE_TYPE = _get("WHISPER_COMPUTE_TYPE", "default")
WHISPER_MODEL_DIR = _get("WHISPER_MODEL_DIR", "/data")
SPEECH_LANGUAGE = _get("SPEECH_LANGUAGE", "de")

# --- AI backend ---
CHAT_STREAM_URL = _get("CHAT_STREAM_URL", "http://alice-agent:8003").rstrip("/")
AI_TIMEOUT_SECONDS = float(_get("AI_TIMEOUT_SECONDS", "15"))

# --- TTS (alice-tts, Phonon over Wyoming) ---
TTS_URI = _get("TTS_URI", "tcp://alice-tts:10200")
# PROJ-159: a run of text without a sentence end is split at the next word end
# once it is longer than this many characters.
SPEECH_MAX_SENTENCE_CHARS = int(_get("SPEECH_MAX_SENTENCE_CHARS", "400"))

# --- Wyoming server ---
WYOMING_PORT = int(_get("WYOMING_PORT", "10300"))

# --- Conversation behaviour ---
SILENCE_TIMEOUT_SECONDS = float(_get("SILENCE_TIMEOUT_SECONDS", "30"))
MIN_AUDIO_SECONDS = float(_get("MIN_AUDIO_SECONDS", "0.5"))

# --- Config files ---
DEVICE_MAPPING_PATH = _get("DEVICE_MAPPING_PATH", "/config/device-mapping.yaml")
INTERRUPT_PHRASES_PATH = _get("INTERRUPT_PHRASES_PATH", "/config/interrupt-phrases.yaml")
HALLUCINATION_PHRASES_PATH = _get(
    "HALLUCINATION_PHRASES_PATH", "/config/hallucination-phrases.yaml"
)

STOP_PHRASES_PATH = _get("STOP_PHRASES_PATH", "/config/stop-phrases.yaml")

# --- Logging ---
LOG_LEVEL = _get("LOG_LEVEL", "INFO").upper()

# --- Speaker Recognition (PROJ-43) ---
# asyncpg DSN; empty → speaker recognition disabled (no DB connection).
POSTGRES_DSN = _get("POSTGRES_DSN", "")
# HuggingFace / SpeechBrain model cache directory.
SPEAKER_MODEL_PATH = _get("SPEAKER_MODEL_PATH", "/data/speaker-model")
# Cosine similarity threshold: scores below this → Guest role.
SPEAKER_THRESHOLD = float(_get("SPEAKER_THRESHOLD", "0.75"))
# PROJ-103: the best user must beat the runner-up by at least this margin
# (cosine score), otherwise the speaker counts as unknown. Per-device override
# in device-mapping.yaml (speaker_min_margin).
SPEAKER_MIN_MARGIN = float(_get("SPEAKER_MIN_MARGIN", "0.05"))
# PROJ-103: how many of the best sample similarities are averaged per user.
SPEAKER_TOP_K = 3
# CUDA device for Speaker-ID model ("cuda" or "cpu").
SPEAKER_DEVICE = _get("SPEAKER_DEVICE", "cuda")

# Spoken waiting messages — played immediately when qwen3 starts reasoning (PROJ-48).
# On the first turn of a session the greeting replaces the waiting message (PROJ-43).
SPEECH_THINKING = {
    "du": "Warte bitte, ich muss kurz überlegen.",
    "sie": "Warten Sie bitte, ich muss kurz überlegen.",
}

# Spoken once when the request waits behind another chat request (PROJ-156); replaces the waiting message above.
SPEECH_QUEUE_WAIT = {
    "du": "Ich beantworte gerade eine andere Anfrage, warte bitte kurz.",
    "sie": "Ich beantworte gerade eine andere Anfrage, warten Sie bitte kurz.",
}

# First-turn greeting waiting messages (llm sessions, PROJ-43).
# {name} is substituted with the speaker's display_name or "Gast".
SPEECH_GREETING_THINKING = {
    "known": "Hallo {name}, einen Moment…",   # U+2026 HORIZONTAL ELLIPSIS
    "guest": "Hallo Gast, einen Moment…",
}

# Spoken error messages (German) — surfaced to the user as TTS audio.
SPEECH_ERRORS = {
    "stt_empty": "Ich habe nichts verstanden, bitte wiederhole das.",
    "audio_too_short": "Die Aufnahme war zu kurz, bitte sprich etwas länger.",
    "stt_failed": "Bei der Spracherkennung ist ein Fehler aufgetreten.",
    "ai_timeout": "Alice antwortet gerade nicht, bitte versuche es erneut.",
    "ai_failed": "Bei der Verarbeitung ist ein Fehler aufgetreten.",
    "unknown_device": "Dieses Gerät ist nicht bei Alice registriert.",
    "enrollment_not_admin": "Enrollment kann nur von einem Administrator gestartet werden.",
}

# ---------------------------------------------------------------------------
# Language configuration (PROJ-63 / PROJ-64)
# ---------------------------------------------------------------------------
# Static, duplicated per container (see alice-auth/main.py and
# alice-agent/app/memory.py for the sibling copies). To add a language:
# append an entry here AND in every other container's copy, then redeploy.
# Used by the voice enrollment dialog (PROJ-64) to match the spoken language
# name against displayName_de; no network call during the live dialog.
LANGUAGES: list[dict[str, str]] = [
    {
        "code": "de",
        "displayName_de": "Deutsch",
        "displayName_en": "German",
        "llm_instruction": "Antworte immer auf Deutsch. Sei präzise und hilfreich.",
    },
    {
        "code": "en",
        "displayName_de": "Englisch",
        "displayName_en": "English",
        "llm_instruction": "Reply in English.",
    },
]

# Language chosen when the spoken answer matches no configured language
# (unintelligible answer, unconfigured language, STT misrecognition). Matches
# the PRD constraint "Sprache: primär Deutsch".
DEFAULT_LANGUAGE_CODE = "de"

# Legacy word-form values of user_profiles.preferences.sprache (see
# alice-agent/app/memory.py LANGUAGE_ALIASES).
LANGUAGE_ALIASES: dict[str, str] = {
    "deutsch": "de",
    "englisch": "en",
}


def normalize_language(value: Optional[str]) -> str:
    """
    Turn a stored profile language into the code sent to the TTS service
    (PROJ-144). Missing/blank → German; legacy word forms → ISO code. Other
    codes are passed through unchanged: alice-tts falls back to the German
    voice (and logs it) for any language it has no voice for.
    """
    code = (value or "").strip().lower()
    if not code:
        return DEFAULT_LANGUAGE_CODE
    return LANGUAGE_ALIASES.get(code, code)


def match_language(transcript: str) -> Optional[str]:
    """
    Match an STT transcription against the German display names of all
    configured languages (PROJ-64).

    STT is German-fixed (SPEECH_LANGUAGE=de), so this is keyword matching
    against a German-fixed transcript, not dynamic language detection. The
    spoken language name is expected in German (e.g. "Französisch").

    Returns the ISO 639-1 code of the first matching language, or None if no
    configured language name appears in the transcript.
    """
    text = transcript.lower()
    for lang in LANGUAGES:
        if lang["displayName_de"].lower() in text:
            return lang["code"]
    return None


# Enrollment dialog prompts (PROJ-43).
SPEECH_ENROLLMENT = {
    "start_user":   "Ich starte die Einrollung eines neuen Nutzers. Wie lautet der Anzeigename?",
    "start_guest":  "Ich starte die Einrollung eines neuen Gastes. Wie lautet der Anzeigename?",
    "confirm_name": "Ich habe verstanden: {name}. Ist das korrekt? Ja oder Nein.",
    "ask_username": "Gut. Wie lautet der Benutzername? Bitte nur Buchstaben und Zahlen.",
    "confirm_username": "Ich habe verstanden: {username}. Ist das korrekt? Ja oder Nein.",
    "username_taken": "Der Benutzername {username} ist bereits vergeben. Bitte nenne einen anderen.",
    "retry_name":   "In Ordnung, bitte nenne den Anzeigenamen erneut.",
    "retry_username": "In Ordnung, bitte nenne den Benutzernamen erneut.",
    "ask_anrede":   "Welche Anrede bevorzugt die Person? Du oder Sie?",
    "ask_sprache":  "Welche Sprache möchtest du verwenden?",
    "done_user":    "Einrollung abgeschlossen. {name} wurde als neuer Nutzer angelegt.",
    "done_guest":   "Einrollung abgeschlossen. {name} wurde als neuer Gast angelegt.",
    "save_failed":  "Die Einrollung konnte nicht gespeichert werden. Bitte versuche es erneut.",
    "aborted":      "Einrollung abgebrochen.",
}


# Devices by stable id, filled at startup (PROJ-103); used by the REST API.
DEVICES_BY_ID: dict[str, Device] = {}


def register_devices(mapping: dict[str, Device]) -> None:
    DEVICES_BY_ID.clear()
    DEVICES_BY_ID.update({d.id: d for d in mapping.values()})


def _unit_float(value: object, field: str, device: str) -> Optional[float]:
    """
    PROJ-103 — validate an optional per-device number in 0..1. Anything else
    (text, bool, out of range) is ignored with a warning, so the global value
    applies and the gateway still starts.
    """
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0.0 <= float(value) <= 1.0:
        logger.warning(
            "Device %r: invalid %s %r (expected a number between 0 and 1) — using the global value",
            device, field, value,
        )
        return None
    return float(value)


def load_device_mapping(path: str = DEVICE_MAPPING_PATH) -> dict[str, Device]:
    """
    Load the source-IP -> Device mapping for Wyoming / HA Voice devices.

    Each entry maps a fixed device IP to a user_id plus a human-readable
    name and room (used for logging and, later, PROJ-43 speaker context).

    Returns an empty mapping (not an error) if the file is missing — every
    device then resolves as 'unknown' and receives a spoken error.
    """
    try:
        with open(path) as f:
            data = yaml.safe_load(f) or {}
    except FileNotFoundError:
        logger.warning("Device mapping file not found: %s", path)
        return {}
    except yaml.YAMLError as exc:
        logger.error("Device mapping YAML is invalid: %s", exc)
        return {}

    raw = data.get("devices", {})
    mapping: dict[str, Device] = {}
    for ip, entry in raw.items():
        if not isinstance(entry, dict):
            logger.error("Skipping device mapping entry (expected fields, got %r): %r", entry, ip)
            continue
        name = str(entry.get("name") or ip).strip()
        room = str(entry.get("room") or "").strip()
        device_id = str(entry.get("id") or ip).strip()
        mapping[str(ip)] = Device(
            name=name,
            room=room,
            id=device_id,
            speaker_threshold=_unit_float(entry.get("speaker_threshold"), "speaker_threshold", name),
            speaker_min_margin=_unit_float(entry.get("speaker_min_margin"), "speaker_min_margin", name),
        )
    logger.info("Loaded %d device mappings", len(mapping))
    return mapping


def load_interrupt_phrases(path: str = INTERRUPT_PHRASES_PATH) -> list[str]:
    """
    Load the configurable barge-in interrupt-phrase list.

    Falls back to a small built-in German list if the file is missing,
    so barge-in still works on a fresh deployment.
    """
    fallback = ["stop", "stopp", "halt", "warte", "moment"]
    try:
        with open(path) as f:
            data = yaml.safe_load(f) or {}
    except FileNotFoundError:
        logger.warning("Interrupt phrases file not found: %s — using fallback", path)
        return fallback
    except yaml.YAMLError as exc:
        logger.error("Interrupt phrases YAML is invalid: %s — using fallback", exc)
        return fallback

    phrases = [str(p).strip().lower() for p in data.get("phrases", []) if str(p).strip()]
    if not phrases:
        logger.warning("Interrupt phrases file empty — using fallback")
        return fallback
    logger.info("Loaded %d interrupt phrases", len(phrases))
    return phrases


_HALLUCINATION_FALLBACK: dict[str, list[str]] = {
    "de": [
        "Bis zum nächsten Mal", "Vielen Dank fürs Zuschauen", "Danke fürs Zuschauen",
        "Untertitel im Auftrag des ZDF", "Untertitel der Amara.org-Community",
        "Untertitelung. BR 2018", "Untertitelung BR", "Untertitelung des BR",
        "Untertitelung im Auftrag des ZDF", "Untertitelung des ZDF",
        "Untertitelung im Auftrag des ZDF für funk", "Untertitel im Auftrag des ZDF für funk",
        "Bis zum nächsten Video", "Abonniert den Kanal", "Tschüss",
        "Vielen Dank", "Danke", "Bis dann",
    ],
    "en": [
        "Thank you for watching", "Thanks for watching", "See you next time",
        "Bye", "Thank you", "Subtitles by the Amara.org community",
    ],
}


def load_hallucination_phrases(path: str = HALLUCINATION_PHRASES_PATH) -> list[str]:
    """
    PROJ-157 — load the known Whisper-hallucination phrases (all languages,
    flattened). The YAML is grouped by language: ``phrases: {de: [...], en: [...]}``.

    Falls back to the built-in list (same content as the example file) if the
    file is missing, empty or invalid, so the gateway always starts.
    """
    fallback = [p for lst in _HALLUCINATION_FALLBACK.values() for p in lst]
    try:
        with open(path) as f:
            data = yaml.safe_load(f)
    except FileNotFoundError:
        logger.warning("Hallucination phrases file not found: %s — using fallback", path)
        return fallback
    except (yaml.YAMLError, OSError) as exc:
        logger.warning("Hallucination phrases file unreadable: %s — using fallback", exc)
        return fallback

    groups = data.get("phrases") if isinstance(data, dict) else None
    if not isinstance(groups, dict):
        logger.warning("Hallucination phrases file empty or invalid — using fallback")
        return fallback
    phrases: list[str] = []
    for lang, items in groups.items():
        if not isinstance(items, list):
            logger.warning("Hallucination phrases: language %r is not a list — ignored", lang)
            continue
        phrases.extend(str(p).strip() for p in items if str(p).strip())
    if not phrases:
        logger.warning("Hallucination phrases file has no phrases — using fallback")
        return fallback
    logger.info("Loaded %d hallucination phrases", len(phrases))
    return phrases


def load_stop_phrases(path: str = STOP_PHRASES_PATH) -> list[str]:
    """
    PROJ-170 — load the stop words that end a voice session (all languages,
    flattened). YAML layout: ``phrases: {de: [...], en: [...]}``.

    Unlike the hallucination list there is no built-in fallback: a missing,
    empty or invalid file logs a warning and yields an empty list (nothing
    counts as a stop word), so the gateway always starts.
    """
    try:
        with open(path) as f:
            data = yaml.safe_load(f)
    except FileNotFoundError:
        logger.warning("Stop phrases file not found: %s — no stop words active", path)
        return []
    except (yaml.YAMLError, OSError) as exc:
        logger.warning("Stop phrases file unreadable: %s — no stop words active", exc)
        return []

    groups = data.get("phrases") if isinstance(data, dict) else None
    if not isinstance(groups, dict):
        logger.warning("Stop phrases file empty or invalid — no stop words active")
        return []
    phrases: list[str] = []
    for lang, items in groups.items():
        if not isinstance(items, list):
            logger.warning("Stop phrases: language %r is not a list — ignored", lang)
            continue
        phrases.extend(str(p).strip() for p in items if str(p).strip())
    if not phrases:
        logger.warning("Stop phrases file has no phrases — no stop words active")
        return []
    logger.info("Loaded %d stop phrases", len(phrases))
    return phrases


# ---------------------------------------------------------------------------
# Voice re-enrollment at a device (PROJ-103)
# ---------------------------------------------------------------------------
# Window in which the wake word at the chosen device starts the re-enrollment.
ENROLL_WINDOW_SECONDS = float(_get("ENROLL_WINDOW_SECONDS", "120"))
# Sentences the user repeats; same count as the WebApp enrollment.
ENROLL_SAMPLE_COUNT = 5
# A recording shorter than this is rejected (asked to repeat the sentence).
ENROLL_MIN_AUDIO_SECONDS = float(_get("ENROLL_MIN_AUDIO_SECONDS", "1.5"))
# Failed attempts at the same sentence before the whole flow is aborted.
ENROLL_MAX_ATTEMPTS = 3
# How long a finished flow stays readable for the WebApp.
ENROLL_RESULT_TTL_SECONDS = 600.0

# Spoken texts and sentences per language; unknown languages fall back to German.
ENROLL_DEVICE_TEXTS: dict[str, dict] = {
    "de": {
        "intro": "Ich lerne jetzt deine Stimme an diesem Gerät ein. Ich sage dir fünf Sätze an, bitte sprich sie nach.",
        "sentence": "Satz {n} von {total}: {sentence}",
        "retry": "Das habe ich nicht verstanden, bitte wiederhole den Satz.",
        "test": "Fast geschafft. Bitte sag jetzt einen beliebigen Satz zum Testen.",
        "done": "Fertig, deine Stimme wurde an diesem Gerät gespeichert.",
        "aborted": "Das Einlernen wurde abgebrochen. Es wurde nichts gespeichert.",
        "save_failed": "Die Stimmproben konnten nicht gespeichert werden.",
        "sentences": [
            "Heute scheint die Sonne über dem ganzen Haus.",
            "Bitte schalte das Licht im Wohnzimmer ein.",
            "Wie wird das Wetter morgen am Nachmittag?",
            "Stelle einen Timer auf zehn Minuten.",
            "Spiele ein ruhiges Lied zum Abendessen.",
        ],
    },
    "en": {
        "intro": "I am now learning your voice on this device. I will read out five sentences, please repeat each one.",
        "sentence": "Sentence {n} of {total}: {sentence}",
        "retry": "I did not catch that, please repeat the sentence.",
        "test": "Almost done. Please say any sentence so I can test it.",
        "done": "Done, your voice has been saved for this device.",
        "aborted": "Enrollment was cancelled. Nothing was saved.",
        "save_failed": "The voice samples could not be saved.",
        "sentences": [
            "The sun is shining over the whole house today.",
            "Please turn on the light in the living room.",
            "What will the weather be like tomorrow afternoon?",
            "Set a timer for ten minutes.",
            "Play a quiet song for dinner.",
        ],
    },
}


def enroll_texts(language: Optional[str]) -> dict:
    """Texts for the device enrollment in the given language (German fallback)."""
    return ENROLL_DEVICE_TEXTS.get(normalize_language(language), ENROLL_DEVICE_TEXTS[DEFAULT_LANGUAGE_CODE])
