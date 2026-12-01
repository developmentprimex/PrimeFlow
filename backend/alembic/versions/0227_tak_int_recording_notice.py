"""Record the Discord notice time for TAK INT."""

from alembic import op
import sqlalchemy as sa

revision = "0227_tak_int_recording_notice"
down_revision = "0226_tak_int_recordings"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("discord_voice_meetings", sa.Column("recording_notice_at", sa.DateTime(timezone=True)))


def downgrade():
    op.drop_column("discord_voice_meetings", "recording_notice_at")
