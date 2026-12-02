"""Save day and period overrides on the confirmed weekly plan."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0229_weekly_short_placement"
down_revision = "0228_weekly_planner_short_plan"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("weekly_planner_short_selections", sa.Column("placement", postgresql.JSONB(), nullable=True))


def downgrade():
    op.drop_column("weekly_planner_short_selections", "placement")
