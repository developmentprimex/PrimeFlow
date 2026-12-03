from sqlalchemy import Boolean, String, false
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class DevelopmentM2EmailReview(Base):
    __tablename__ = "development_m2_email_reviews"

    message_id: Mapped[str] = mapped_column(String(1024), primary_key=True)
    is_discussed: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=false())
    is_closed: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=false())
