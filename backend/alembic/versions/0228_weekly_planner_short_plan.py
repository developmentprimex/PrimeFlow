"""Store confirmed weekly task selections."""
from alembic import op
import sqlalchemy as sa

revision = "0228_weekly_planner_short_plan"
down_revision = "0227_tak_int_recording_notice"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "weekly_planner_short_selections",
        sa.Column("week_start", sa.Date(), primary_key=True),
        sa.Column("kind", sa.String(12), primary_key=True),
        sa.Column("reference_id", sa.Uuid(), primary_key=True),
    )


def downgrade():
    op.drop_table("weekly_planner_short_selections")
