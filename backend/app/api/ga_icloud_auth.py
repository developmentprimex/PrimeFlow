"""Pairing-token authentication shared by the iPhone import endpoints."""
import hmac

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ga_icloud_sync_connection import GaIcloudSyncConnection
from app.services.ga_icloud_sync import connection_id_from_token, hash_connection_token


async def connection_from_sync_token(
    db: AsyncSession, raw_token: str | None, *, lock: bool = False,
) -> GaIcloudSyncConnection:
    token = (raw_token or "").strip()
    connection_id = connection_id_from_token(token)
    if connection_id is None:
        raise HTTPException(status_code=401, detail="Invalid sync token")

    statement = select(GaIcloudSyncConnection).where(
        GaIcloudSyncConnection.id == connection_id,
        GaIcloudSyncConnection.revoked_at.is_(None),
    )
    if lock:
        statement = statement.with_for_update()
    connection = (await db.execute(statement)).scalar_one_or_none()
    if connection is None or not hmac.compare_digest(connection.token_hash, hash_connection_token(token)):
        raise HTTPException(status_code=401, detail="Invalid sync token")
    return connection
