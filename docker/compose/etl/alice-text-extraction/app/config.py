"""Configuration from environment variables (see .env.example)."""
from __future__ import annotations

import os
from dataclasses import dataclass


def _bool(value: str | None) -> bool:
    return (value or "").strip().lower() in ("1", "true", "yes", "on")


@dataclass
class Settings:
    registry_url: str = "http://alice-source-registry:8012"
    registry_timeout_seconds: float = 120
    concurrency: int = 2
    poll_seconds: float = 10
    heartbeat_seconds: float = 60
    ocr_page_timeout_seconds: float = 120
    file_timeout_seconds: float = 600
    max_file_mb: float = 200
    language_min_chars: int = 100
    text_min_chars: int = 10
    text_min_quality: float = 0.6
    ocr_languages: str = "deu+eng"
    ocr_languages_zh: str = "chi_sim+deu+eng"
    osd_min_orientation_confidence: float = 2.0
    osd_min_script_confidence: float = 0.5
    ocr_rotation_min_ratio: float = 1.5
    ocr_rotation_min_diff: int = 15
    ocr_dpi: int = 300
    nas_root: str = "/mnt/nas"
    missing_retry_seconds: int = 3600
    nas_retry_seconds: float = 60
    registry_grace_seconds: float = 60
    batch: bool = False
    postgres_dsn: str = ""
    reread_page: int = 200
    reread_pause_seconds: float = 30
    # sheet music recognition (PROJ-181)
    gateway_url: str = "http://alice-llm-gateway:8011"
    gateway_key: str = ""
    sheet_model: str = ""
    sheet_timeout_seconds: float = 300
    sheet_retry_seconds: float = 60
    sheet_max_tokens: int = 1024
    sheet_readable_min_ratio: float = 0.6
    sheet_image_max_side: int = 1600
    sheet_scan_pause_seconds: float = 5
    sheet_scan_page: int = 50
    sheet_scan_attempts: int = 3

    @classmethod
    def from_env(cls) -> "Settings":
        env = os.environ
        d = cls()

        def num(name, default, typ=float):
            raw = env.get(name)
            return typ(raw) if raw not in (None, "") else default

        s = cls(
            registry_url=(env.get("REGISTRY_URL") or d.registry_url).rstrip("/"),
            concurrency=max(1, num("EXTRACT_CONCURRENCY", d.concurrency, int)),
            poll_seconds=num("EXTRACT_POLL_SECONDS", d.poll_seconds),
            heartbeat_seconds=num("EXTRACT_HEARTBEAT_SECONDS", d.heartbeat_seconds),
            ocr_page_timeout_seconds=num("EXTRACT_OCR_PAGE_TIMEOUT_SECONDS", d.ocr_page_timeout_seconds),
            file_timeout_seconds=num("EXTRACT_FILE_TIMEOUT_SECONDS", d.file_timeout_seconds),
            max_file_mb=num("EXTRACT_MAX_FILE_MB", d.max_file_mb),
            language_min_chars=num("EXTRACT_LANGUAGE_MIN_CHARS", d.language_min_chars, int),
            text_min_chars=num("EXTRACT_TEXT_MIN_CHARS", d.text_min_chars, int),
            text_min_quality=num("EXTRACT_TEXT_MIN_QUALITY", d.text_min_quality),
            ocr_languages=env.get("EXTRACT_OCR_LANGUAGES") or d.ocr_languages,
            ocr_languages_zh=env.get("EXTRACT_OCR_LANGUAGES_ZH") or d.ocr_languages_zh,
            osd_min_orientation_confidence=num("EXTRACT_OSD_MIN_ORIENTATION_CONFIDENCE", d.osd_min_orientation_confidence),
            osd_min_script_confidence=num("EXTRACT_OSD_MIN_SCRIPT_CONFIDENCE", d.osd_min_script_confidence),
            ocr_rotation_min_ratio=num("EXTRACT_OCR_ROTATION_MIN_RATIO", d.ocr_rotation_min_ratio),
            ocr_rotation_min_diff=num("EXTRACT_OCR_ROTATION_MIN_DIFF", d.ocr_rotation_min_diff, int),
            ocr_dpi=num("EXTRACT_OCR_DPI", d.ocr_dpi, int),
            nas_root=(env.get("EXTRACT_NAS_ROOT") or d.nas_root).rstrip("/") or "/",
            missing_retry_seconds=num("EXTRACT_MISSING_RETRY_SECONDS", d.missing_retry_seconds, int),
            nas_retry_seconds=num("EXTRACT_NAS_RETRY_SECONDS", d.nas_retry_seconds),
            registry_grace_seconds=num("EXTRACT_REGISTRY_GRACE_SECONDS", d.registry_grace_seconds),
            batch=_bool(env.get("EXTRACT_BATCH")),
            postgres_dsn=env.get("POSTGRES_DSN", ""),
            reread_page=max(1, num("EXTRACT_REREAD_PAGE", d.reread_page, int)),
            reread_pause_seconds=num("EXTRACT_REREAD_PAUSE_SECONDS", d.reread_pause_seconds),
            gateway_url=(env.get("LLM_GATEWAY_URL") or d.gateway_url).rstrip("/"),
            gateway_key=env.get("LLM_GATEWAY_KEY") or "",
            sheet_model=env.get("SHEET_MODEL") or "",
            sheet_timeout_seconds=num("SHEET_LLM_TIMEOUT_SECONDS", d.sheet_timeout_seconds),
            sheet_retry_seconds=num("SHEET_LLM_RETRY_SECONDS", d.sheet_retry_seconds),
            sheet_max_tokens=num("SHEET_MAX_TOKENS", d.sheet_max_tokens, int),
            sheet_readable_min_ratio=num("SHEET_READABLE_MIN_RATIO", d.sheet_readable_min_ratio),
            sheet_image_max_side=max(256, num("SHEET_IMAGE_MAX_SIDE", d.sheet_image_max_side, int)),
            sheet_scan_pause_seconds=num("SHEET_SCAN_PAUSE_SECONDS", d.sheet_scan_pause_seconds),
            sheet_scan_page=max(1, num("SHEET_SCAN_PAGE", d.sheet_scan_page, int)),
            sheet_scan_attempts=max(1, num("SHEET_SCAN_ATTEMPTS", d.sheet_scan_attempts, int)),
        )
        return s
