"""Create the annual leave rules register."""
import sqlalchemy as sa
from alembic import op

revision = "0256_annual_leave_rules"
down_revision = "0255_annual_leave_report_details"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "annual_leave_rules",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("threshold_months", sa.Integer(), nullable=True),
        sa.Column("monthly_days", sa.Numeric(5, 2), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade():
    op.drop_table("annual_leave_rules")
