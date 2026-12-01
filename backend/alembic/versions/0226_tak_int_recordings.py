"""Link TAK INT voice sessions to meeting occurrences."""

from alembic import op
import sqlalchemy as sa

revision = "0226_tak_int_recordings"
down_revision = "0225_task_eight_am_override"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("meetings", sa.Column("related_external_meeting_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_meetings_related_external", "meetings", "meetings",
        ["related_external_meeting_id"], ["id"], ondelete="SET NULL",
    )
    op.create_index("ix_meetings_related_external_meeting_id", "meetings", ["related_external_meeting_id"])
    op.create_table(
        "tak_int_recordings",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("meeting_id", sa.Uuid(), sa.ForeignKey("meetings.id", ondelete="CASCADE"), nullable=False),
        sa.Column("occurrence_date", sa.Date(), nullable=False),
        sa.Column("voice_session_id", sa.Uuid(), sa.ForeignKey("discord_voice_meetings.id", ondelete="SET NULL"), unique=True),
        sa.Column("manual_requested", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("stop_requested", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.UniqueConstraint("meeting_id", "occurrence_date", name="uq_tak_int_recording_occurrence"),
    )
    op.create_index("ix_tak_int_recording_date", "tak_int_recordings", ["occurrence_date"])


def downgrade():
    op.drop_index("ix_tak_int_recording_date", table_name="tak_int_recordings")
    op.drop_table("tak_int_recordings")
    op.drop_index("ix_meetings_related_external_meeting_id", table_name="meetings")
    op.drop_constraint("fk_meetings_related_external", "meetings", type_="foreignkey")
    op.drop_column("meetings", "related_external_meeting_id")
