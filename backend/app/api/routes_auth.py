"""Login aligned with Streamlit Dashboard auth."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.app.domain.shared.auth import authenticate, load_shared_password
from backend.app.domain.shared.settings import load_settings

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    operator_id: str = Field(..., min_length=1)
    password: str = Field(..., min_length=1)


class LoginResponse(BaseModel):
    operator_id: str
    display: str


class ModelInfoResponse(BaseModel):
    llm_provider: str = ""
    llm_model: str = ""
    vision_provider: str = ""
    vision_model: str = ""
    image_provider: str = ""
    image_model: str = ""


@router.post("/login", response_model=LoginResponse)
def login(body: LoginRequest) -> LoginResponse:
    if not load_shared_password():
        raise HTTPException(status_code=503, detail="未配置 DASHBOARD_PASSWORD / dashboard_auth.yaml")
    try:
        op = authenticate(body.operator_id, body.password)
    except ValueError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    return LoginResponse(operator_id=op, display=op)


@router.get("/models", response_model=ModelInfoResponse)
def current_models() -> ModelInfoResponse:
    try:
        settings = load_settings()
    except Exception:  # noqa: BLE001
        return ModelInfoResponse()
    llm = getattr(settings, "llm", None)
    vision = getattr(settings, "vision_llm", None)
    img = None
    try:
        from backend.app.domain.shared.settings import get_image_generation_settings

        img = get_image_generation_settings(settings)
    except Exception:  # noqa: BLE001
        img = None
    return ModelInfoResponse(
        llm_provider=str(getattr(llm, "provider", "") or ""),
        llm_model=str(getattr(llm, "model", "") or ""),
        vision_provider=str(getattr(vision, "provider", "") or ""),
        vision_model=str(getattr(vision, "model", "") or ""),
        image_provider=str(getattr(img, "provider", "") or ""),
        image_model=str(getattr(img, "model", "") or ""),
    )
