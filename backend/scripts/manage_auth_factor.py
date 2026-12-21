"""Issue a setup code or reset a lost authenticator from an authorized backend host."""

import argparse
import asyncio
from datetime import timedelta
from secrets import token_urlsafe

from sqlalchemy import delete, select, update

from app.auth.factors import factor_cipher, now, setup_hash
from app.db import SessionLocal
from app.models.auth_factor import AuthChallenge, AuthFactor
from app.models.refresh_token import RefreshToken
from app.models.user import User


async def issue_setup_code(email: str, *, reset: bool) -> str:
    factor_cipher()
    code = token_urlsafe(24)
    async with SessionLocal.begin() as db:
        user = await db.scalar(select(User).where(User.email == email, User.is_active.is_(True)).with_for_update())
        if user is None:
            raise SystemExit("Active user not found")
        if user.email == "primeflow-mcp@primexeu.com" and user.username == "primeflow-mcp":
            raise SystemExit("This service account does not use interactive sign-in")
        factor = await db.get(AuthFactor, user.id, with_for_update=True)
        if factor is None:
            factor = AuthFactor(user_id=user.id)
            db.add(factor)
        elif factor.totp_secret and not reset:
            raise SystemExit("Already enrolled. Use --reset only after verifying the user's identity.")
        factor.setup_code_hash = setup_hash(code)
        factor.setup_expires_at = now() + timedelta(hours=24)
        factor.totp_secret = None
        factor.totp_counter = None
        factor.passkey_id = None
        factor.passkey_public_key = None
        factor.passkey_sign_count = None
        factor.failed_attempts = 0
        factor.blocked_until = None
        await db.execute(delete(AuthChallenge).where(AuthChallenge.user_id == user.id))
        await db.execute(update(RefreshToken).where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
                         .values(revoked_at=now()))
    return code


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("email")
    parser.add_argument("--reset", action="store_true")
    args = parser.parse_args()
    print(asyncio.run(issue_setup_code(args.email.strip(), reset=args.reset)))


if __name__ == "__main__":
    main()
