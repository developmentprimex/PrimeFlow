"""Store Mira's proposed comments for Discord Development recordings."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0224_mira_task_comments'
down_revision = '0223_marker_discussion'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'mira_meeting_task_comments',
        sa.Column('meeting_id', postgresql.UUID(as_uuid=True),
                  sa.ForeignKey('discord_voice_meetings.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('proposals', postgresql.JSONB(), nullable=False),
    )


def downgrade():
    op.drop_table('mira_meeting_task_comments')
