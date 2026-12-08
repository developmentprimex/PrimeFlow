"""Link recordings to a session and store transcript-based summaries."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0241_meeting_session_summary"
down_revision = "0240_task_comments_no_symbol"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("meeting_recordings", sa.Column("occurrence_date", sa.Date(), nullable=True))
    op.create_table(
        "meeting_session_summaries",
        sa.Column("meeting_id", sa.Uuid(), sa.ForeignKey("meetings.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("occurrence_date", sa.Date(), primary_key=True),
        sa.Column("note_page_id", sa.Uuid(), sa.ForeignKey("meeting_note_pages.id", ondelete="SET NULL")),
        sa.Column("inherits_page", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("status", sa.String(16)),
        sa.Column("fingerprint", sa.String(64)),
        sa.Column("source", postgresql.JSONB()),
        sa.Column("result", postgresql.JSONB()),
        sa.Column("lease_id", sa.Uuid()),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
    )


def downgrade():
    op.drop_table("meeting_session_summaries")
    op.drop_column("meeting_recordings", "occurrence_date")
