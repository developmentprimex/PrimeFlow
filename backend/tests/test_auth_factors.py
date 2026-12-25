import asyncio
import json
import os
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from uuid import uuid4

import cbor2
import httpx
import pyotp
import pytest
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from webauthn.helpers import bytes_to_base64url

from app.api.routers import auth
from app.auth.security import decode_token, get_password_hash
from app.config import settings
from app.db import get_db
from app.models.enums import UserRole
from app.models.user import User
from scripts import manage_auth_factor


def device_response(challenge, private_key, credential_id, *, registering=False, origin="https://primeflow.example.com"):
    client_data = json.dumps({"type": "webauthn.create" if registering else "webauthn.get",
                              "challenge": challenge, "origin": origin}).encode()
    response = {"clientDataJSON": bytes_to_base64url(client_data)}
    rp_hash = sha256(b"primeflow.example.com").digest()
    if registering:
        coordinates = private_key.public_key().public_numbers()
        key = cbor2.dumps({1: 2, 3: -7, -1: 1, -2: coordinates.x.to_bytes(32, "big"), -3: coordinates.y.to_bytes(32, "big")})
        auth_data = rp_hash + b"\x45" + bytes(4) + bytes(16) + len(credential_id).to_bytes(2, "big") + credential_id + key
        response["attestationObject"] = bytes_to_base64url(cbor2.dumps({"fmt": "none", "authData": auth_data, "attStmt": {}}))
    else:
        auth_data = rp_hash + b"\x05" + (1).to_bytes(4, "big")
        signature = private_key.sign(auth_data + sha256(client_data).digest(), ec.ECDSA(hashes.SHA256()))
        response.update(authenticatorData=bytes_to_base64url(auth_data), signature=bytes_to_base64url(signature))
    encoded_id = bytes_to_base64url(credential_id)
    return {"id": encoded_id, "rawId": encoded_id, "type": "public-key", "response": response}


def test_enrollment_session_and_passkey_options(monkeypatch):
    url = os.getenv("AUTH_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Requires a disposable, migrated PostgreSQL database")

    async def exercise():
        engine = create_async_engine(url)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        email = f"auth-ga-{uuid4().hex}@example.com"
        password = "example of a fixture password"
        monkeypatch.setattr(settings, "GA_USER_EMAIL", email)
        monkeypatch.setattr(settings, "AUTH_MFA_MODE", "pilot")
        monkeypatch.setattr(settings, "AUTH_MFA_ENCRYPTION_KEY", SecretStr(Fernet.generate_key().decode()))
        monkeypatch.setattr(settings, "FRONTEND_URL", "https://primeflow.example.com")
        monkeypatch.setattr(manage_auth_factor, "SessionLocal", sessions)
        app = FastAPI()
        app.include_router(auth.router, prefix="/api/auth")

        async def test_db():
            async with sessions() as db:
                yield db

        app.dependency_overrides[get_db] = test_db
        async with sessions.begin() as db:
            db.add(User(email=email, full_name="Fixture GA", role=UserRole.MANAGER,
                        password_hash=get_password_hash(password), is_active=True))

        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://primeflow.example.com") as client:
                sign_in = {"email": email, "password": password}
                initial = await client.post("/api/auth/login", json=sign_in)
                old_access = {"Authorization": f"Bearer {initial.json()['access_token']}"}
                setup_code = await manage_auth_factor.issue_setup_code(email, reset=False)
                assert (await client.post("/api/auth/refresh")).status_code == 401
                assert (await client.get("/api/auth/me", headers=old_access)).status_code == 401
                step = await client.post("/api/auth/login", json=sign_in)
                assert step.json()["next_step"] == "setup"
                assert "set-cookie" not in step.headers
                challenge = {"challenge_id": step.json()["challenge_id"]}
                setup = await client.post("/api/auth/factor/setup", json={**challenge, "setup_code": setup_code})
                assert setup.status_code == 200
                assert setup.headers["cache-control"] == "no-store"
                code = pyotp.TOTP(setup.json()["setup_key"]).now()
                verified = await client.post("/api/auth/factor/verify", json={**challenge, "code": code})
                assert verified.status_code == 200
                assert verified.json()["offer_passkey"] is True
                refresh_cookie = client.cookies.get(auth.REFRESH_COOKIE_NAME)
                claims = decode_token(refresh_cookie)
                assert claims["amr"] == "totp"
                assert claims["exp"] - claims["iat"] == 7 * 24 * 60 * 60

                access = {"Authorization": f"Bearer {verified.json()['access_token']}"}
                register = await client.post("/api/auth/passkey/register-options", headers=access)
                assert register.status_code == 200
                assert register.json()["options"]["authenticatorSelection"]["userVerification"] == "required"
                bad_registration = await client.post("/api/auth/passkey/register", headers=access,
                    json={"challenge_id": register.json()["challenge_id"], "credential": {}})
                assert bad_registration.status_code == 400
                assert (await client.post("/api/auth/passkey/register", headers=access,
                    json={"challenge_id": register.json()["challenge_id"], "credential": {}})).status_code == 401

                second = await client.post("/api/auth/login", json=sign_in)
                assert second.json()["next_step"] == "totp"
                replay = await client.post("/api/auth/factor/verify", json={"challenge_id": second.json()["challenge_id"], "code": code})
                assert replay.status_code == 401
                assert (await client.post("/api/auth/refresh")).status_code == 200
                assert client.cookies.get(auth.REFRESH_COOKIE_NAME) == refresh_cookie
                assert (await client.post("/api/auth/logout")).status_code == 200
                assert (await client.get("/api/auth/me", headers=access)).status_code == 401
                assert (await client.post("/api/auth/refresh", headers={"Cookie": f"{auth.REFRESH_COOKIE_NAME}={refresh_cookie}"})).status_code == 401

                next_code = pyotp.TOTP(setup.json()["setup_key"]).at(datetime.now(timezone.utc) + timedelta(seconds=30))
                verified = await client.post("/api/auth/factor/verify", json={"challenge_id": second.json()["challenge_id"], "code": next_code})
                access = {"Authorization": f"Bearer {verified.json()['access_token']}"}
                registration = (await client.post("/api/auth/passkey/register-options", headers=access)).json()
                key = ec.generate_private_key(ec.SECP256R1())
                device_id = uuid4().bytes
                credential = device_response(registration["options"]["challenge"], key, device_id, registering=True)
                assert (await client.post("/api/auth/passkey/register", headers=access,
                    json={"challenge_id": registration["challenge_id"], "credential": credential})).status_code == 204
                await client.post("/api/auth/logout")
                assertion = (await client.post("/api/auth/passkey/options", json={"email": email})).json()
                purpose = {"challenge_id": assertion["challenge_id"]}
                challenge_value = assertion["options"]["challenge"]
                wrong_origin = device_response(challenge_value, key, device_id, origin="https://other.example.com")
                assert (await client.post("/api/auth/passkey/login", json={**purpose, "credential": wrong_origin})).status_code == 401
                credential = device_response(challenge_value, key, device_id)
                assert (await client.post("/api/auth/passkey/login", json={**purpose, "credential": credential})).status_code == 200
                claims = decode_token(client.cookies.get(auth.REFRESH_COOKIE_NAME))
                assert claims["amr"] == "passkey"
                assert claims["exp"] - claims["iat"] == 30 * 24 * 60 * 60
                assert (await client.post("/api/auth/passkey/login", json={**purpose, "credential": credential})).status_code == 401

                from unittest.mock import AsyncMock
                from app.services.primeflow_report import GmailService

                monkeypatch.setattr(settings, "AUTH_EMAIL_CODE_ACCOUNT", email)
                monkeypatch.setattr(GmailService, "__init__", lambda self: None)
                delivery = AsyncMock()
                monkeypatch.setattr(GmailService, "send_login_code", delivery)
                await client.post("/api/auth/logout")
                monkeypatch.setattr(settings, "AUTH_EMAIL_CODE_ALL", True)
                monkeypatch.setattr(settings, "AUTH_EMAIL_CODE_ACCOUNT", "")
                async with sessions.begin() as db:
                    await db.execute(delete(auth.AuthFactor).where(auth.AuthFactor.user_id == auth.User.id,
                                                                  auth.User.email == email))
                step = (await client.post("/api/auth/login", json=sign_in)).json()
                assert step["next_step"] == "email"
                assert (await client.post("/api/auth/login", json=sign_in)).json() == step
                delivery.assert_awaited_once()
                recipient, body = delivery.await_args.args
                assert recipient == email
                import re
                delivered_code = re.search(r"\b[0-9]{6}\b", body).group()
                verify = {"challenge_id": step["challenge_id"], "code": delivered_code}
                assert (await client.post("/api/auth/factor/verify", json=verify)).status_code == 200
                assert decode_token(client.cookies.get(auth.REFRESH_COOKIE_NAME))["amr"] == "email"
                assert (await client.post("/api/auth/refresh")).status_code == 200
                assert (await client.post("/api/auth/factor/verify", json=verify)).status_code == 401
        finally:
            async with sessions.begin() as db:
                await db.execute(delete(User).where(User.email == email))
            await engine.dispose()

    asyncio.run(exercise())


def test_totp_rejects_previous_counter(monkeypatch):
    moment = datetime(2026, 12, 21, 8, tzinfo=timezone.utc)
    monkeypatch.setattr(auth.factors, "now", lambda: moment)
    totp = pyotp.TOTP(pyotp.random_base32())
    previous = moment - timedelta(seconds=30)
    previous_code = totp.at(previous)
    counter = auth.factors.verify_totp(totp.secret, previous_code, None)
    assert counter is not None
    assert auth.factors.verify_totp(totp.secret, previous_code, counter) is None
