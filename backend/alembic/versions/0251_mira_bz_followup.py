"""Store Mira task comparisons and follow-up confirmations."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB


revision = "0251_mira_bz_followup"
down_revision = "0250_mira_private_meeting_edits"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "mira_bz_runs",
        sa.Column("meeting_id", sa.Uuid(), sa.ForeignKey("discord_voice_meetings.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("baseline", JSONB(), nullable=False),
        sa.Column("report", JSONB()),
        sa.Column("next_check_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("lease", sa.Uuid()),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index("ix_mira_bz_runs_next_check_at", "mira_bz_runs", ["next_check_at"])
    op.create_table(
        "mira_bz_followups",
        sa.Column("meeting_id", sa.Uuid(), sa.ForeignKey("mira_bz_runs.meeting_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("task_id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("fingerprint", sa.String(64), primary_key=True),
        sa.Column("data", JSONB(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("reviewed_meeting_id", sa.Uuid(), sa.ForeignKey("discord_voice_meetings.id", ondelete="SET NULL")),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("discord_claim", sa.Uuid()),
        sa.Column("discord_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_mira_bz_followups_user_id", "mira_bz_followups", ["user_id"])


def downgrade():
    op.drop_table("mira_bz_followups")
    op.drop_table("mira_bz_runs")
