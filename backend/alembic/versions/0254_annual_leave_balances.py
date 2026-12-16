"""Store the latest imported leave balance per employee."""
import sqlalchemy as sa
from alembic import op

revision = "0254_annual_leave_balances"
down_revision = "0253_annual_leave_requests"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "annual_leave_balances",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("as_of", sa.Date(), nullable=False),
        sa.Column("days", sa.Numeric(9, 2), nullable=False),
    )


def downgrade():
    op.drop_table("annual_leave_balances")
