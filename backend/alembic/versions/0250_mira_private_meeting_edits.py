"""Store private edits to Mira Discord meetings."""

import sqlalchemy as sa
from alembic import op

revision = "0250_mira_private_meeting_edits"
down_revision = "0249_short_department_confirm"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "mira_private_meeting_edits",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column(
            "meeting_id", sa.Uuid(), sa.ForeignKey("discord_voice_meetings.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("section", sa.String(12), primary_key=True),
        sa.Column("item_id", sa.String(50), primary_key=True),
        sa.Column("content", sa.Text()),
        sa.Column("version", sa.Integer(), nullable=False),
    )
    op.create_index("ix_mira_private_meeting_edits_meeting_id", "mira_private_meeting_edits", ["meeting_id"])


def downgrade():
    op.drop_table("mira_private_meeting_edits")
