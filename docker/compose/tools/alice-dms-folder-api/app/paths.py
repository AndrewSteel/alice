"""Pure path logic: normalisation, sort key, conflict classification."""
from __future__ import annotations

import posixpath

MOUNT = "/mnt/nas"
MAX_PATH = 500


class PathError(Exception):
    def __init__(self, code: str):
        self.code = code


def normalize(raw: str) -> str:
    """Collapse //, . and .. and strip a trailing slash. Relative input stays relative (rejected later)."""
    n = posixpath.normpath(raw)
    # POSIX keeps a leading '//' as is; collapse it to one slash
    return "/" + n.lstrip("/") if n.startswith("//") else n


def inside_mount(path: str) -> bool:
    return path == MOUNT or path.startswith(MOUNT + "/")


def validate_folder_path(raw) -> str:
    """Normalised path for saving or raise PathError(code)."""
    if not isinstance(raw, str) or not raw.strip():
        raise PathError("path_required")
    if "\x00" in raw:
        raise PathError("outside_mount")
    if len(raw) > MAX_PATH:
        raise PathError("path_too_long")
    p = normalize(raw.strip())
    if not p.startswith("/") or not inside_mount(p):
        raise PathError("outside_mount")
    if p == MOUNT:
        raise PathError("path_is_mount")
    if len(p) > MAX_PATH:
        raise PathError("path_too_long")
    return p


def browse_path(raw: str | None) -> str:
    """Normalised path for browsing (default /mnt/nas) or PathError('outside_mount')."""
    if raw is None or not raw.strip():
        return MOUNT
    if "\x00" in raw:
        raise PathError("outside_mount")
    p = normalize(raw.strip())
    if not p.startswith("/") or not inside_mount(p):
        raise PathError("outside_mount")
    return p


def sort_key(path: str) -> tuple:
    """Compare per path segment, case-insensitive: a < a/x < a-b."""
    return tuple(s.lower() for s in path.split("/"))


def conflict_type(candidate: str, active_paths: list[str]) -> str | None:
    """exact > ancestor (candidate lies below a registered folder) > descendant (contains one)."""
    if candidate == MOUNT:
        return None
    active = [p for p in active_paths if p != MOUNT]
    if candidate in active:
        return "exact"
    if any(candidate.startswith(a + "/") for a in active):
        return "ancestor"
    if any(a.startswith(candidate + "/") for a in active):
        return "descendant"
    return None
