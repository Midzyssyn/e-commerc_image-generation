"""Unified error body."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import Request
from fastapi.responses import JSONResponse

from backend.app.schemas.common import ErrorBody


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    body = ErrorBody(code="internal_error", message=str(exc) or "Internal error", detail=None)
    return JSONResponse(status_code=500, content=body.model_dump())


def error_response(
    status_code: int,
    code: str,
    message: str,
    detail: Optional[Any] = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content=ErrorBody(code=code, message=message, detail=detail).model_dump(),
    )
