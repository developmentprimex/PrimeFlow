"""Keep the preceding symbol on the current comment receipt."""

from alembic import op
import sqlalchemy as sa


revision = "0222_marker_previous_symbol"
down_revision = "0221_merge_mira_development"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("task_marker_comment_inbox", sa.Column("previous_symbol", sa.Text()))


def downgrade() -> None:
    op.drop_column("task_marker_comment_inbox", "previous_symbol")
