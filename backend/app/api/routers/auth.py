from __future__ import annotations

import hmac
import json
import secrets
import smtplib
import uuid

from datetime import datetime, timedelta, timezone

import pyotp
from fastapi import APIRouter, Cookie, Depends, HTTPException, Response, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from webauthn import (generate_authentication_options, generate_registration_options, options_to_json,
                      verify_authentication_response, verify_registration_response)
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import AuthenticatorSelectionCriteria, PublicKeyCredentialDescriptor, UserVerificationRequirement

from app.auth import factors
from app.auth.security import (
    ACCESS_TOKEN_TYPE,
    REFRESH_TOKEN_TYPE,
    create_access_token,
    create_refresh_token,
    decode_token,
    require_token_type,
    verify_password,
)
from app.api.deps import get_current_user, http_bearer
from app.config import settings
from app.db import get_db
from app.models.auth_factor import AuthChallenge, AuthFactor
from app.models.refresh_token import RefreshToken
from app.models.user import User
from app.schemas.auth import FactorResponse, LoginRequest, PasskeyFinishRequest, PasskeyStartRequest, SetupRequest, TokenResponse, TotpRequest
from app.schemas.user import UserOut
from app.services.ga_identity import is_ga_user


router = APIRouter()

REFRESH_COOKIE_NAME = "primex_refresh"


@router.get("/features")
async def auth_features(response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return {"passkeys": settings.AUTH_MFA_MODE != "off"}


def _refresh_cookie_options(*, max_age: int | None = None) -> dict[str, object]:
    options: dict[str, object] = {
        "httponly": True,
        "secure": settings.auth_cookie_secure,
        "samesite": settings.auth_cookie_samesite,
        "path": "/api/auth",
    }
    if settings.AUTH_COOKIE_DOMAIN:
        options["domain"] = settings.AUTH_COOKIE_DOMAIN
    if max_age is not None:
        options["max_age"] = max_age
    return options


@router.post("/login", response_model=TokenResponse | FactorResponse)
async def login(payload: LoginRequest, response: Response, db: AsyncSession = Depends(get_db)) -> TokenResponse | FactorResponse:
    response.headers["Cache-Control"] = "no-store"
    result = await db.execute(select(User).where(User.email == payload.email))
    user = result.scalar_one_or_none()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Inactive user")

    if settings.AUTH_MFA_MODE != "off":
        factor = await db.get(AuthFactor, user.id, with_for_update=True)
        if factors.mfa_required(user, factor):
            if factor is None and settings.AUTH_EMAIL_CODE_ALL:
                from sqlalchemy.dialects.postgresql import insert
                await db.execute(insert(AuthFactor).values(user_id=user.id).on_conflict_do_nothing(index_elements=["user_id"]))
                factor = await db.get(AuthFactor, user.id, with_for_update=True)
            if factor is None:
                raise HTTPException(403, "Contact your administrator for an authenticator setup code")
            factors.check_factor_lock(factor)
            if factors.email_code_enabled(user):
                from app.services.primeflow_report import GmailService

                pending = await db.scalar(select(AuthChallenge).where(
                    AuthChallenge.user_id == user.id, AuthChallenge.purpose == "email",
                    AuthChallenge.expires_at > factors.now() + timedelta(minutes=4),
                ))
                if pending:
                    return FactorResponse(challenge_id=pending.id, next_step="email")
                challenge = await factors.create_challenge(db, factor, "email")
                code = f"{secrets.randbelow(1_000_000):06d}"
                challenge.data = factors.factor_cipher().encrypt(code.encode())
                try:
                    await GmailService().send_login_code(user.email,
                                                       f"Your PrimeFlow sign-in code is {code}. It expires in 5 minutes.")
                except (ValueError, OSError, smtplib.SMTPException) as exc:
                    raise HTTPException(503, "Could not send the email code. Try again.") from exc
                await db.commit()
                return FactorResponse(challenge_id=challenge.id, next_step="email")
            purpose = "totp" if factor.totp_secret else "setup"
            challenge = await factors.create_challenge(db, factor, purpose)
            await db.commit()
            return FactorResponse(challenge_id=challenge.id, next_step=purpose)

    return await _start_session(db, response, user)


async def _start_session(db: AsyncSession, response: Response, user: User,
                         method: str | None = None, *, offer_passkey: bool = False) -> TokenResponse:
    now = datetime.now(timezone.utc)
    jti = uuid.uuid4().hex
    days = 30 if method == "passkey" else 7 if method else None
    refresh_token, expires_at = create_refresh_token(user_id=user.id, jti=jti, authentication_method=method, days=days)
    access_token = create_access_token(user_id=user.id, role=user.role.value, department_id=user.department_id,
                                       session_id=jti, authentication_method=method, session_expires_at=expires_at)

    db.add(RefreshToken(user_id=user.id, jti=jti, expires_at=expires_at))
    await db.commit()

    response.headers["Cache-Control"] = "no-store"
    response.set_cookie(
        REFRESH_COOKIE_NAME,
        refresh_token,
        **_refresh_cookie_options(max_age=int((expires_at - now).total_seconds())),
    )

    return TokenResponse(access_token=access_token, offer_passkey=offer_passkey)


@router.post("/factor/setup")
async def start_totp_setup(payload: SetupRequest, response: Response, db: AsyncSession = Depends(get_db)) -> dict:
    challenge, factor, user = await factors.load_challenge(db, payload.challenge_id, "setup", "setup-totp")
    if factor.totp_secret:
        raise HTTPException(409, "Authenticator already configured")
    try:
        factors.confirm_setup(factor, payload.setup_code)
    except HTTPException:
        await factors.reject_factor(db, factor, "Invalid or expired setup code")
    secret = pyotp.random_base32()
    challenge.purpose = "setup-totp"
    challenge.data = factors.factor_cipher().encrypt(secret.encode())
    await db.commit()
    response.headers["Cache-Control"] = "no-store"
    return {"setup_key": secret, "setup_uri": pyotp.TOTP(secret).provisioning_uri(user.email, issuer_name="PrimeFlow")}


@router.post("/factor/verify", response_model=TokenResponse)
async def verify_totp(payload: TotpRequest, response: Response, db: AsyncSession = Depends(get_db)) -> TokenResponse:
    challenge, factor, user = await factors.load_challenge(db, payload.challenge_id, "totp", "setup-totp", "email")
    if challenge.purpose == "email":
        if not challenge.data or not hmac.compare_digest(factors.factor_cipher().decrypt(challenge.data), payload.code.encode()):
            await factors.reject_factor(db, factor, "Invalid email code")
        factors.clear_factor_lock(factor)
        await db.delete(challenge)
        return await _start_session(db, response, user, "email", offer_passkey=is_ga_user(user) and factor.passkey_id is None)
    enrolling = challenge.purpose == "setup-totp"
    encrypted = challenge.data if enrolling else factor.totp_secret
    if not encrypted or (enrolling and (factor.totp_secret or not factor.setup_expires_at or factor.setup_expires_at <= factors.now())):
        raise HTTPException(401, "Sign-in expired. Start again.")
    counter = factors.verify_totp(factors.factor_cipher().decrypt(encrypted).decode(), payload.code, factor.totp_counter)
    if counter is None:
        await factors.reject_factor(db, factor, "Invalid or already used authenticator code")
    factor.totp_counter = counter
    if enrolling:
        factor.totp_secret = encrypted
        factor.setup_code_hash = None
        factor.setup_expires_at = None
    factors.clear_factor_lock(factor)
    await db.delete(challenge)
    return await _start_session(db, response, user, "totp", offer_passkey=is_ga_user(user) and factor.passkey_id is None)


async def _recent_mfa_session(credentials, user: User, db: AsyncSession) -> None:
    try:
        claims = decode_token(credentials.credentials)
        require_token_type(claims, ACCESS_TOKEN_TYPE)
        session_id = claims["sid"]
    except (AttributeError, KeyError, ValueError):
        raise HTTPException(403, "Sign in with a verification code first") from None
    session = await db.scalar(select(RefreshToken).where(RefreshToken.jti == session_id, RefreshToken.user_id == user.id))
    if (settings.AUTH_MFA_MODE == "off" or not is_ga_user(user) or claims.get("amr") not in {"totp", "email"} or session is None
            or session.revoked_at is not None or session.created_at < factors.now() - timedelta(minutes=10)):
        raise HTTPException(403, "Sign in with a verification code first")


@router.post("/passkey/register-options")
async def passkey_register_options(response: Response, user: User = Depends(get_current_user),
                                   credentials=Depends(http_bearer), db: AsyncSession = Depends(get_db)) -> dict:
    await _recent_mfa_session(credentials, user, db)
    factor = await db.get(AuthFactor, user.id, with_for_update=True)
    if factor is None or factor.passkey_id is not None:
        raise HTTPException(409, "Passkey already configured or enrollment unavailable")
    rp_id, _ = factors.passkey_site()
    challenge = await factors.create_challenge(db, factor, "passkey-register")
    options = generate_registration_options(
        rp_id=rp_id, rp_name="PrimeFlow", user_name=user.email, user_id=user.id.bytes,
        user_display_name=user.full_name, challenge=challenge.data,
        authenticator_selection=AuthenticatorSelectionCriteria(user_verification=UserVerificationRequirement.REQUIRED),
    )
    await db.commit()
    response.headers["Cache-Control"] = "no-store"
    return {"challenge_id": challenge.id, "options": json.loads(options_to_json(options))}


@router.post("/passkey/register", status_code=204, response_model=None)
async def passkey_register(payload: PasskeyFinishRequest, user: User = Depends(get_current_user),
                           credentials=Depends(http_bearer), db: AsyncSession = Depends(get_db)) -> Response:
    await _recent_mfa_session(credentials, user, db)
    challenge, factor, owner = await factors.load_challenge(db, payload.challenge_id, "passkey-register")
    if owner.id != user.id or factor.passkey_id is not None:
        raise HTTPException(403, "Passkey enrollment unavailable")
    rp_id, origin = factors.passkey_site()
    await db.delete(challenge)
    try:
        result = verify_registration_response(credential=payload.credential, expected_challenge=challenge.data,
                                              expected_rp_id=rp_id, expected_origin=origin, require_user_verification=True)
    except (ValueError, WebAuthnException):
        await db.commit()
        raise HTTPException(400, "Could not register the passkey") from None
    factor.passkey_id = result.credential_id
    factor.passkey_public_key = result.credential_public_key
    factor.passkey_sign_count = result.sign_count
    await db.commit()
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@router.post("/passkey/options")
async def passkey_options(payload: PasskeyStartRequest, response: Response, db: AsyncSession = Depends(get_db)) -> dict:
    if settings.AUTH_MFA_MODE == "off":
        raise HTTPException(404, "Passkey unavailable")
    user = await db.scalar(select(User).where(User.email == payload.email, User.is_active.is_(True)))
    factor = await db.get(AuthFactor, user.id, with_for_update=True) if is_ga_user(user) else None
    if factor is None or not factor.passkey_id:
        raise HTTPException(401, "Passkey unavailable for this sign-in")
    factors.check_factor_lock(factor)
    rp_id, _ = factors.passkey_site()
    challenge = await db.scalar(select(AuthChallenge).where(AuthChallenge.user_id == user.id,
                                  AuthChallenge.purpose == "passkey-login", AuthChallenge.expires_at > factors.now()))
    if challenge is None:
        challenge = await factors.create_challenge(db, factor, "passkey-login")
    options = generate_authentication_options(rp_id=rp_id, challenge=challenge.data,
                allow_credentials=[PublicKeyCredentialDescriptor(id=factor.passkey_id)],
                user_verification=UserVerificationRequirement.REQUIRED)
    await db.commit()
    response.headers["Cache-Control"] = "no-store"
    return {"challenge_id": challenge.id, "options": json.loads(options_to_json(options))}


@router.post("/passkey/login", response_model=TokenResponse)
async def passkey_login(payload: PasskeyFinishRequest, response: Response, db: AsyncSession = Depends(get_db)) -> TokenResponse:
    challenge, factor, user = await factors.load_challenge(db, payload.challenge_id, "passkey-login")
    if not is_ga_user(user) or not factor.passkey_id or not factor.passkey_public_key:
        raise HTTPException(401, "Passkey unavailable for this sign-in")
    rp_id, origin = factors.passkey_site()
    try:
        result = verify_authentication_response(credential=payload.credential, expected_challenge=challenge.data,
                    expected_rp_id=rp_id, expected_origin=origin, credential_public_key=factor.passkey_public_key,
                    credential_current_sign_count=factor.passkey_sign_count or 0, require_user_verification=True)
        if result.credential_id != factor.passkey_id:
            raise ValueError("Unexpected credential")
    except (ValueError, WebAuthnException):
        raise HTTPException(401, "Could not verify the passkey") from None
    await db.delete(challenge)
    factors.clear_factor_lock(factor)
    factor.passkey_sign_count = result.new_sign_count
    return await _start_session(db, response, user, "passkey")


@router.post("/refresh", response_model=TokenResponse)
async def refresh(
    response: Response,
    refresh_cookie: str | None = Cookie(default=None, alias=REFRESH_COOKIE_NAME),
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    if not refresh_cookie:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing refresh token")

    try:
        payload = decode_token(refresh_cookie)
        require_token_type(payload, REFRESH_TOKEN_TYPE)
        user_id = uuid.UUID(str(payload.get("sub")))
        jti = str(payload.get("jti"))
    except Exception:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")

    now = datetime.now(timezone.utc)
    token_row = (
        await db.execute(
            select(RefreshToken).where(
                RefreshToken.user_id == user_id, RefreshToken.jti == jti, RefreshToken.revoked_at.is_(None)
            )
        )
    ).scalar_one_or_none()
    if token_row is None or token_row.expires_at <= now:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token expired")

    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Inactive user")

    method = payload.get("amr")
    if method in factors.FACTOR_METHODS:
        response.headers["Cache-Control"] = "no-store"
        access_token = create_access_token(user_id=user.id, role=user.role.value, department_id=user.department_id,
                                           session_id=jti, authentication_method=method, session_expires_at=token_row.expires_at)
        return TokenResponse(access_token=access_token)
    if settings.AUTH_MFA_MODE != "off" and factors.legacy_session_requires_mfa(user, await db.get(AuthFactor, user.id)):
        raise HTTPException(401, "Sign in with two-factor authentication")

    # The refresh token is deliberately not rotated here. Rotation logged users
    # out whenever two tabs refreshed together, or when a slow response was
    # dropped by the browser after the old token had already been revoked.
    # It stays valid until logout or its own expiry.
    #
    # A session that is still in use must not hit that expiry, so once less
    # than half the lifetime remains a fresh token is issued alongside it. The
    # old one is left to expire on its own, which keeps a second tab or a
    # dropped response from ending the session.
    keep_original_expiry = settings.AUTH_EMAIL_CODE_ALL and factors.mfa_required(user, None)
    if not keep_original_expiry and token_row.expires_at - now < timedelta(days=settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS / 2):
        new_jti = uuid.uuid4().hex
        new_refresh_token, new_expires_at = create_refresh_token(user_id=user.id, jti=new_jti, session_id=str(payload.get("sid") or jti))
        db.add(RefreshToken(user_id=user.id, jti=new_jti, expires_at=new_expires_at))
        await db.commit()
        response.set_cookie(
            REFRESH_COOKIE_NAME,
            new_refresh_token,
            **_refresh_cookie_options(max_age=int((new_expires_at - now).total_seconds())),
        )

    access_token = create_access_token(user_id=user.id, role=user.role.value, department_id=user.department_id, session_id=str(payload.get("sid") or jti))
    return TokenResponse(access_token=access_token)


@router.post("/logout")
async def logout(
    response: Response,
    refresh_cookie: str | None = Cookie(default=None, alias=REFRESH_COOKIE_NAME),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if refresh_cookie:
        try:
            payload = decode_token(refresh_cookie)
            require_token_type(payload, REFRESH_TOKEN_TYPE)
            user_id = uuid.UUID(str(payload.get("sub")))
            jti = str(payload.get("jti"))
            now = datetime.now(timezone.utc)
            token_row = (
                await db.execute(select(RefreshToken).where(RefreshToken.user_id == user_id, RefreshToken.jti == jti))
            ).scalar_one_or_none()
            if token_row and token_row.revoked_at is None:
                token_row.revoked_at = now
                if settings.GA_PERSONAL_ENABLED:
                    from app.models.ga_personal import GaPersonalUnlock
                    await db.execute(update(GaPersonalUnlock).where(GaPersonalUnlock.user_id == user_id).values(revoked=True))
                    # Invalidate the original session identity even after a refresh renewal.
                    await db.execute(update(RefreshToken).where(
                        RefreshToken.user_id == user_id,
                        RefreshToken.jti == str(payload.get("sid") or jti),
                    ).values(revoked_at=now))
                await db.commit()
        except Exception:
            pass

    response.delete_cookie(
        REFRESH_COOKIE_NAME,
        path="/api/auth",
        domain=settings.AUTH_COOKIE_DOMAIN,
        secure=settings.auth_cookie_secure,
        samesite=settings.auth_cookie_samesite,
    )
    return {"status": "ok"}


@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(get_current_user)) -> UserOut:
    return UserOut(
        id=user.id,
        email=user.email,
        username=user.username,
        full_name=user.full_name,
        role=user.role,
        department_id=user.department_id,
        is_active=user.is_active,
    )

