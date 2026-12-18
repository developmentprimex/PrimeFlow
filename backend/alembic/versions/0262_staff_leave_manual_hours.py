"""Store manual values for the staff leave hour columns."""

import sqlalchemy as sa
from alembic import op

revision = "0262_staff_leave_manual_hours"
down_revision = "0261_leave_request_type"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("leave_hour_overrides", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("users", "leave_hour_overrides")
