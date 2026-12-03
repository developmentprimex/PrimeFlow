"""Persist Discord attendance observed by the passive 1H recorder."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0231_ga_meeting_attendance"
down_revision = "0230_daily_rlz_reason_pause"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("discord_voice_meetings", sa.Column("observed_discord_members", JSONB()))


def downgrade():
    op.drop_column("discord_voice_meetings", "observed_discord_members")
