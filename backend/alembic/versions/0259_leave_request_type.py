"""Keep the employee's choice of leave type on the request."""

import sqlalchemy as sa
from alembic import op

revision = "0259_leave_request_type"
down_revision = "0258_common_leave_type"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("annual_leave_requests", sa.Column("leave_type", sa.String(32)))


def downgrade():
    op.drop_column("annual_leave_requests", "leave_type")
