from __future__ import annotations

import uuid

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.auth.factors import FACTOR_METHODS, legacy_session_requires_mfa
from app.auth.security import ACCESS_TOKEN_TYPE, decode_token, require_token_type
from app.config import settings
from app.db import get_db
from app.models.auth_factor import AuthFactor
from app.models.refresh_token import RefreshToken
from app.models.user import User
from app.models.enums import UserRole


http_bearer = HTTPBearer(auto_error=False)


async def check_browser_session(db: AsyncSession, user: User, payload: dict) -> None:
    session_id = payload.get("sid")
    if session_id and payload.get("amr") in FACTOR_METHODS:
        active = await db.scalar(select(RefreshToken.id).where(
            RefreshToken.user_id == user.id, RefreshToken.jti == session_id,
            RefreshToken.revoked_at.is_(None), RefreshToken.expires_at > func.now(),
        ))
        if not active:
            raise HTTPException(401, "Session ended")
    elif session_id and settings.AUTH_MFA_MODE != "off" and legacy_session_requires_mfa(user, await db.get(AuthFactor, user.id)):
        raise HTTPException(401, "Sign in with two-factor authentication")


def is_claude_request(credentials: HTTPAuthorizationCredentials | None = Depends(http_bearer)) -> bool:
    """Read provenance from the signed API token on authenticated creation routes."""
    if credentials is None:
        return False
    try:
        payload = decode_token(credentials.credentials)
    except ValueError:
        return False
    return payload.get("type") == ACCESS_TOKEN_TYPE and payload.get("via_claude") is True


async def get_current_user(
    db: AsyncSession = Depends(get_db),
    credentials: HTTPAuthorizationCredentials | None = Depends(http_bearer),
) -> User:
    if credentials is None or not credentials.credentials:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")

    try:
        payload = decode_token(credentials.credentials)
        require_token_type(payload, ACCESS_TOKEN_TYPE)
        user_id = uuid.UUID(str(payload.get("sub")))
    except Exception:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")

    result = await db.execute(
        select(User).options(joinedload(User.department)).where(User.id == user_id)
    )
    user = result.scalar_one_or_none()
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Inactive user")
    await check_browser_session(db, user, payload)
    return user


def require_roles(*roles: UserRole):
    async def _inner(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")
        return user

    return _inner


require_admin = require_roles(UserRole.ADMIN)
require_manager_or_admin = require_roles(UserRole.ADMIN, UserRole.MANAGER)

