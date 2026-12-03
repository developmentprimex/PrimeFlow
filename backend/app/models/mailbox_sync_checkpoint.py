from datetime import datetime

from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class MailboxSyncCheckpoint(Base):
    __tablename__ = "mailbox_sync_checkpoints"

    source: Mapped[str] = mapped_column(String(16), primary_key=True)
    processed_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
