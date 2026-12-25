from datetime import datetime, timedelta, timezone
from hashlib import sha256
from hmac import compare_digest
from secrets import token_bytes
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import pyotp
from cryptography.fernet import Fernet
from fastapi import HTTPException
from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.auth_factor import AuthChallenge, AuthFactor
from app.models.user import User

FACTOR_METHODS = {"totp", "passkey", "email"}


def now() -> datetime:
    return datetime.now(timezone.utc)


def email_code_enabled(user: User) -> bool:
    return settings.AUTH_EMAIL_CODE_ALL or user.email.casefold() == settings.AUTH_EMAIL_CODE_ACCOUNT.strip().casefold()


def mfa_required(user: User, factor: AuthFactor | None) -> bool:
    # This is the existing dedicated MCP service account, not a configurable user exemption.
    if user.email == "primeflow-mcp@primexeu.com" and user.username == "primeflow-mcp":
        return False
    return (settings.AUTH_EMAIL_CODE_ALL and settings.AUTH_MFA_MODE != "off") or settings.AUTH_MFA_MODE == "required" or (settings.AUTH_MFA_MODE == "pilot" and factor is not None)


def legacy_session_requires_mfa(user: User, factor: AuthFactor | None) -> bool:
    if settings.AUTH_EMAIL_CODE_ALL and settings.AUTH_MFA_MODE == "pilot":
        # Preserve pre-rollout sessions until expiry. Previously enrolled accounts
        # keep their existing MFA requirement.
        return factor is not None and bool(factor.setup_code_hash or factor.totp_secret or factor.passkey_id
                                           or user.email.casefold() == settings.AUTH_EMAIL_CODE_ACCOUNT.strip().casefold())
    return mfa_required(user, factor)


def factor_cipher() -> Fernet:
    key = settings.AUTH_MFA_ENCRYPTION_KEY
    try:
        return Fernet(key.get_secret_value() if key else "")
    except (ValueError, TypeError):
        raise HTTPException(503, "Authenticator setup is unavailable") from None


def passkey_site() -> tuple[str, str]:
    origin = urlsplit(settings.FRONTEND_URL)
    if not origin.hostname or (origin.scheme != "https" and origin.hostname != "localhost"):
        raise HTTPException(503, "Passkeys require a secure PrimeFlow origin")
    return origin.hostname, f"{origin.scheme}://{origin.netloc}"


def setup_hash(code: str) -> str:
    return sha256(code.strip().encode()).hexdigest()


def confirm_setup(factor: AuthFactor, setup_code: str) -> None:
    if (not factor.setup_code_hash or not factor.setup_expires_at or factor.setup_expires_at <= now()
            or not compare_digest(factor.setup_code_hash, setup_hash(setup_code))):
        raise HTTPException(401, "Invalid or expired setup code")


def verify_totp(secret: str, code: str, previous: int | None) -> int | None:
    totp = pyotp.TOTP(secret)
    current_time = now()
    for offset in (0, -1, 1):
        candidate = current_time + timedelta(seconds=offset * totp.interval)
        counter = int(candidate.timestamp()) // totp.interval
        if (previous is None or counter > previous) and compare_digest(totp.at(candidate), code):
            return counter
    return None


def check_factor_lock(factor: AuthFactor) -> None:
    if factor.blocked_until and factor.blocked_until > now():
        raise HTTPException(429, "Too many attempts. Try again in 10 minutes.")


async def reject_factor(db: AsyncSession, factor: AuthFactor, detail: str) -> None:
    if factor.blocked_until and factor.blocked_until <= now():
        factor.failed_attempts = 0
    factor.failed_attempts += 1
    if factor.failed_attempts >= 5:
        factor.blocked_until = now() + timedelta(minutes=10)
    await db.commit()
    raise HTTPException(401, detail)


def clear_factor_lock(factor: AuthFactor) -> None:
    factor.failed_attempts = 0
    factor.blocked_until = None


async def create_challenge(db: AsyncSession, factor: AuthFactor, purpose: str) -> AuthChallenge:
    # Callers lock the factor before replacing a pending challenge.
    await db.execute(delete(AuthChallenge).where(
        AuthChallenge.user_id == factor.user_id,
        or_(AuthChallenge.purpose == purpose, AuthChallenge.expires_at <= now()),
    ))
    challenge = AuthChallenge(id=uuid4(), user_id=factor.user_id, purpose=purpose,
                              expires_at=now() + timedelta(minutes=5))
    if purpose.startswith("passkey"):
        challenge.data = token_bytes(32)
    db.add(challenge)
    return challenge


async def load_challenge(db: AsyncSession, challenge_id: UUID, *purposes: str) -> tuple[AuthChallenge, AuthFactor, User]:
    if settings.AUTH_MFA_MODE == "off":
        raise HTTPException(404, "Authenticator unavailable")
    user_id = await db.scalar(select(AuthChallenge.user_id).where(AuthChallenge.id == challenge_id))
    if user_id is None:
        raise HTTPException(401, "Sign-in expired. Start again.")
    factor = await db.get(AuthFactor, user_id, with_for_update=True)
    challenge = await db.get(AuthChallenge, challenge_id)
    user = await db.get(User, user_id)
    if (factor is None or challenge is None or challenge.purpose not in purposes or challenge.expires_at <= now()
            or user is None or not user.is_active or not mfa_required(user, factor)):
        raise HTTPException(401, "Sign-in expired. Start again.")
    if not challenge.purpose.startswith("passkey") and (challenge.purpose == "email") != email_code_enabled(user):
        raise HTTPException(401, "Sign-in method changed. Start again.")
    check_factor_lock(factor)
    return challenge, factor, user
