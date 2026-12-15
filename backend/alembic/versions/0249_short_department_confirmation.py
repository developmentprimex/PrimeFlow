"""Store Weekly Planner Short confirmations by department."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0249_short_department_confirm"
down_revision = "0248_calendar_holidays"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("weekly_planner_short_weeks", sa.Column(
        "department_confirmations", JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb"),
    ))
    op.execute("""
        UPDATE weekly_planner_short_weeks AS week
        SET department_confirmations = COALESCE((
            SELECT jsonb_object_agg(department.id::text, jsonb_build_object(
                'confirmed_at', week.confirmed_at,
                'confirmed_by', week.confirmed_by,
                'confirmed_by_name', week.confirmed_by_name
            ))
            FROM departments AS department
        ), '{}'::jsonb)
        WHERE week.confirmed_at IS NOT NULL
    """)


def downgrade():
    op.drop_column("weekly_planner_short_weeks", "department_confirmations")
