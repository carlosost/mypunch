"""Typed API errors → error envelope (ADR-007)."""
from __future__ import annotations


class ApiError(Exception):
    status_code = 500
    code = "INTERNAL_ERROR"

    def __init__(self, message: str, field: str | None = None):
        super().__init__(message)
        self.message = message
        self.field = field


class NotFoundError(ApiError):
    status_code = 404
    code = "NOT_FOUND"


class NotReadyError(ApiError):
    status_code = 409
    code = "NOT_READY"
