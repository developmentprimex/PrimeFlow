"""Store the additional Excel fields of the staff leave report."""
import sqlalchemy as sa
from alembic import op

revision = "0255_annual_leave_report_details"
down_revision = "0254_annual_leave_balances"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("annual_leave_balances", sa.Column("report_details", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("annual_leave_balances", "report_details")
