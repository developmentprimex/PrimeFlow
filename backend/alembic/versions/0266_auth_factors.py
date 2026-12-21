"""Store authenticator enrollment and short-lived sign-in challenges."""

import sqlalchemy as sa
from alembic import op

revision = "0266_auth_factors"
down_revision = "0265_task_attachments"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "auth_factors",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("totp_secret", sa.LargeBinary()),
        sa.Column("totp_counter", sa.Integer()),
        sa.Column("setup_code_hash", sa.String(64)),
        sa.Column("setup_expires_at", sa.DateTime(timezone=True)),
        sa.Column("passkey_id", sa.LargeBinary(), unique=True),
        sa.Column("passkey_public_key", sa.LargeBinary()),
        sa.Column("passkey_sign_count", sa.BigInteger()),
        sa.Column("failed_attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("blocked_until", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "auth_challenges",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("auth_factors.user_id", ondelete="CASCADE"), nullable=False),
        sa.Column("purpose", sa.String(24), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("data", sa.LargeBinary()),
    )
    op.create_index("ix_auth_challenges_user_id", "auth_challenges", ["user_id"])
    op.create_index("ix_auth_challenges_expires_at", "auth_challenges", ["expires_at"])


def downgrade():
    op.drop_table("auth_challenges")
    op.drop_table("auth_factors")
