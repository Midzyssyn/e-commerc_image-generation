"""Shared API schemas."""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field


class ErrorBody(BaseModel):
    code: str
    message: str
    detail: Optional[Any] = None


class StageResult(BaseModel):
    step_id: str
    status: str = Field(description="ok | error | skipped")
    input: dict[str, Any] = Field(default_factory=dict)
    output: dict[str, Any] = Field(default_factory=dict)
    error: Optional[str] = None


class JobResponse(BaseModel):
    id: str
    pipeline: str
    status: str
    stages: list[StageResult] = Field(default_factory=list)
