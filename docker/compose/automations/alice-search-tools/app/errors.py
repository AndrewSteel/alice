"""Errors of the tools: every one becomes an explicit error result, never an empty list (PROJ-128)."""
from __future__ import annotations


class ToolError(Exception):
    code = "error"

    def __init__(self, message: str, **extra):
        super().__init__(message)
        self.message = message
        self.extra = extra

    def result(self) -> dict:
        return {"error": self.code, "message": self.message, **self.extra}


class Unavailable(ToolError):
    code = "search_unavailable"


class InvalidParameter(ToolError):
    code = "invalid_parameter"

    def __init__(self, parameter: str, value, reason: str):
        super().__init__(f"Ungültiger Parameter {parameter} = {value!r}: {reason}", parameter=parameter, value=value)


class NotFound(ToolError):
    code = "not_found"


class Deleted(ToolError):
    code = "deleted"


class AccessDenied(ToolError):
    code = "access_denied"
