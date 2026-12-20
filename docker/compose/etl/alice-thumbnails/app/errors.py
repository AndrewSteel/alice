"""Failure kinds of the stage `thumbnail`. Messages are shown in the register: plain German, no NAS paths."""


class RenderError(Exception):
    pass


class PermanentError(RenderError):
    """Cannot go away by retrying (unsupported format, password, broken file) → failed_permanent at once."""


class TransientError(RenderError):
    """Timeout, crash of the converter / renderer, out of memory, unexpected → backoff of the register."""

PROTECTED = "PDF ist passwortgeschützt"  # PDF needs a password and none of the stored ones fits
