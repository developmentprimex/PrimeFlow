"""Store discussion state for task marker comments."""

from alembic import op
import sqlalchemy as sa


revision = "0223_marker_discussion"
down_revision = "0222_marker_previous_symbol"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("tasks", sa.Column("marker_discussed_at", sa.DateTime(timezone=True)))
    op.add_column("tasks", sa.Column("marker_discussed_by", sa.Uuid()))
    op.create_foreign_key(
        "fk_tasks_marker_discussed_by", "tasks", "users",
        ["marker_discussed_by"], ["id"], ondelete="SET NULL",
    )
    op.add_column("tasks", sa.Column("marker_discussed_title", sa.Boolean()))
    op.add_column("task_symbol_comment_events", sa.Column("discussed_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("task_symbol_comment_events", "discussed_at")
    op.drop_column("tasks", "marker_discussed_title")
    op.drop_constraint("fk_tasks_marker_discussed_by", "tasks", type_="foreignkey")
    op.drop_column("tasks", "marker_discussed_by")
    op.drop_column("tasks", "marker_discussed_at")
