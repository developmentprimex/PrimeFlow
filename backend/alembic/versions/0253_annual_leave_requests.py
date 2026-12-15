"""Store annual leave applications and their department decisions."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision = "0253_annual_leave_requests"
down_revision = "0252_mira_bz_checks"
branch_labels = None
depends_on = None


def upgrade():
    approval_status = postgresql.ENUM(
        "pending", "approved", "rejected", name="common_approval_status", create_type=False
    )
    op.create_table(
        "annual_leave_requests",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("number", sa.BigInteger(), sa.Identity(), nullable=False, unique=True),
        sa.Column("requester_user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("reviewer_user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("department_id", sa.Uuid(), sa.ForeignKey("departments.id"), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("start_time", sa.Time()),
        sa.Column("end_time", sa.Time()),
        sa.Column("return_date", sa.Date()),
        sa.Column("note", sa.String(1000)),
        sa.Column("status", approval_status, server_default="pending", nullable=False),
        sa.Column("decision_note", sa.String(1000)),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_annual_leave_requests_requester_user_id", "annual_leave_requests", ["requester_user_id"])
    op.create_index("ix_annual_leave_requests_reviewer_user_id", "annual_leave_requests", ["reviewer_user_id"])


def downgrade():
    op.drop_table("annual_leave_requests")
