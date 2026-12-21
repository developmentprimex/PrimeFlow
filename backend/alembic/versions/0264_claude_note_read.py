"""Track shared acknowledgement of Claude PX Notes."""

import sqlalchemy as sa
from alembic import op

revision = "0264_claude_note_read"
down_revision = "0263_claude_creation_source"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("ga_notes", sa.Column("claude_read_at", sa.DateTime(timezone=True)))
    op.add_column("ga_notes", sa.Column("claude_read_by", sa.Uuid()))
    op.create_foreign_key(
        "fk_ga_notes_claude_read_by", "ga_notes", "users",
        ["claude_read_by"], ["id"], ondelete="SET NULL",
    )


def downgrade():
    op.drop_constraint("fk_ga_notes_claude_read_by", "ga_notes", type_="foreignkey")
    op.drop_column("ga_notes", "claude_read_by")
    op.drop_column("ga_notes", "claude_read_at")
