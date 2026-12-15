"""Persist the manual Mira BZ checks for a meeting."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0252_mira_bz_checks"
down_revision = "0251_mira_bz_followup"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "mira_bz_checks",
        sa.Column("meeting_id", sa.Uuid(), sa.ForeignKey("discord_voice_meetings.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("ko1", JSONB()),
        sa.Column("ko2", JSONB()),
    )


def downgrade():
    op.drop_table("mira_bz_checks")
