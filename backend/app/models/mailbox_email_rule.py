from uuid import UUID, uuid4

from sqlalchemy import Boolean, CheckConstraint, String, false
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class MailboxEmailRule(Base):
    __tablename__ = "mailbox_email_rules"
    __table_args__ = (
        CheckConstraint("sender_address IS NOT NULL OR subject_text IS NOT NULL", name="has_condition"),
        CheckConstraint(
            "(subject_text IS NULL AND subject_mode IS NULL) OR "
            "(subject_text IS NOT NULL AND subject_mode IS NOT NULL AND subject_mode IN ('starts_with', 'contains'))",
            name="subject_condition",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    sender_address: Mapped[str | None] = mapped_column(String(254))
    subject_text: Mapped[str | None] = mapped_column(String(255))
    subject_mode: Mapped[str | None] = mapped_column(String(16))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=false())
