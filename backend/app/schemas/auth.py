from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    offer_passkey: bool = False


class FactorResponse(BaseModel):
    challenge_id: UUID
    next_step: Literal["setup", "totp", "email"]


class SetupRequest(BaseModel):
    challenge_id: UUID
    setup_code: str = Field(min_length=20, max_length=64)


class TotpRequest(BaseModel):
    challenge_id: UUID
    code: str = Field(pattern=r"^[0-9]{6}$")


class PasskeyStartRequest(BaseModel):
    email: EmailStr


class PasskeyFinishRequest(BaseModel):
    challenge_id: UUID
    credential: dict[str, Any]


