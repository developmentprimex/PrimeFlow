"""Record Weekly Planner Short confirmations and link decisions to tasks."""
from alembic import op
import sqlalchemy as sa

revision = "0236_weekly_short_confirmation"
down_revision = "0235_ga_iphone_notes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "weekly_planner_short_weeks",
        sa.Column("week_start", sa.Date(), primary_key=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True)),
        sa.Column("confirmed_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("confirmed_by_name", sa.String(100)),
    )
    op.add_column("weekly_planner_short_points", sa.Column("task_id", sa.Uuid()))
    op.create_foreign_key(
        "fk_weekly_short_point_task", "weekly_planner_short_points", "tasks",
        ["task_id"], ["id"], ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_weekly_short_point_task", "weekly_planner_short_points", type_="foreignkey")
    op.drop_column("weekly_planner_short_points", "task_id")
    op.drop_table("weekly_planner_short_weeks")
