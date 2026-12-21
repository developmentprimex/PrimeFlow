"""Store attachments for regular task records."""

import sqlalchemy as sa
from alembic import op

revision = "0265_task_attachments"
down_revision = "0264_claude_note_read"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "task_attachments",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("task_id", sa.Uuid(), sa.ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_task_attachments_task_id", "task_attachments", ["task_id"])


def downgrade():
    op.drop_table("task_attachments")
