from __future__ import annotations

from collections.abc import AsyncGenerator

from sqlalchemy import MetaData
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import settings


NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

metadata = MetaData(naming_convention=NAMING_CONVENTION)


class Base(DeclarativeBase):
    metadata = metadata


server_settings = {}
if settings.DB_TRANSACTION_READ_ONLY is not None:
    server_settings["default_transaction_read_only"] = "on" if settings.DB_TRANSACTION_READ_ONLY else "off"

engine = create_async_engine(
    settings.DATABASE_URL,
    connect_args={"server_settings": server_settings} if server_settings else {},
    pool_pre_ping=True,
    pool_size=settings.DB_POOL_SIZE,
    max_overflow=settings.DB_MAX_OVERFLOW,
    pool_timeout=settings.DB_POOL_TIMEOUT,
    pool_recycle=settings.DB_POOL_RECYCLE,
    pool_use_lifo=True,
)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with SessionLocal() as session:
        yield session
        # Marker notifications are queued during a write and delivered only after
        # the successful endpoint has committed it. Inbox/read state is separate.
        pending = session.info.pop("pending_marker_notifications", [])
        if pending:
            import logging
            from app.services.notifications import publish_notification

            for notification in pending:
                try:
                    await publish_notification(user_id=notification.user_id, notification=notification)
                except Exception:
                    logging.getLogger(__name__).exception("Could not publish marker notification %s", notification.id)


