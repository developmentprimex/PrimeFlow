"""Store employment dates and approved annual leave settlements."""

import sqlalchemy as sa
from alembic import op

revision = "0257_pv_employment_start_date"
down_revision = "0256_annual_leave_rules"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("employment_start_date", sa.Date(), nullable=True))
    op.add_column("annual_leave_requests", sa.Column("common_entry_id", sa.Uuid(), nullable=True))
    op.create_foreign_key("fk_annual_leave_common_entry", "annual_leave_requests", "common_entries",
                          ["common_entry_id"], ["id"], ondelete="SET NULL")
    op.create_table(
        "annual_leave_settlements",
        sa.Column("request_id", sa.Uuid(), sa.ForeignKey("annual_leave_requests.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("actual_start", sa.Time()),
        sa.Column("actual_end", sa.Time()),
        sa.Column("overtime_minutes", sa.Integer(), nullable=False),
        sa.CheckConstraint("overtime_minutes BETWEEN 0 AND 480", name="ck_annual_leave_settlement_overtime"),
        sa.CheckConstraint(
            "(actual_start IS NULL AND actual_end IS NULL) OR "
            "(actual_start IS NOT NULL AND actual_end IS NOT NULL AND actual_start <= actual_end)",
            name="ck_annual_leave_settlement_times",
        ),
    )


def downgrade():
    op.drop_table("annual_leave_settlements")
    op.drop_constraint("fk_annual_leave_common_entry", "annual_leave_requests", type_="foreignkey")
    op.drop_column("annual_leave_requests", "common_entry_id")
    op.drop_column("users", "employment_start_date")
