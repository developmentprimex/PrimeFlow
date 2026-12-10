"""Store manual BZ ME reviews per external meeting session."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0242_meeting_bz_review"
down_revision = "0241_meeting_session_summary"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "meeting_bz_reviews",
        sa.Column("meeting_id", sa.Uuid(), sa.ForeignKey("meetings.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("occurrence_date", sa.Date(), primary_key=True),
        sa.Column("events", postgresql.JSONB(), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True)),
        sa.Column("report_at", sa.DateTime(timezone=True)),
        sa.Column("delivery_run_id", sa.Uuid(), sa.ForeignKey("primeflow_report_delivery_runs.id", ondelete="SET NULL")),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_meeting_bz_reviews_report_at", "meeting_bz_reviews", ["report_at"])


def downgrade():
    op.drop_index("ix_meeting_bz_reviews_report_at", table_name="meeting_bz_reviews")
    op.drop_table("meeting_bz_reviews")
