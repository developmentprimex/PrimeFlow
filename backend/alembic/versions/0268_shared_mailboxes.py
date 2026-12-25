"""Shared mailboxes opened in PrimeFlow, who may open each one, who manages that, and emails waiting for approval."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0268_shared_mailboxes"
down_revision = "0267_claude_confirmations"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "shared_mailboxes",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("email", sa.String(320), nullable=False, unique=True),
        sa.Column("display_name", sa.String(120), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "shared_mailbox_members",
        sa.Column("mailbox_id", sa.Uuid(), sa.ForeignKey("shared_mailboxes.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("send_mode", sa.String(16), nullable=False, server_default="direct"),
        sa.Column("is_approver", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("granted_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("granted_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("send_mode IN ('none', 'approval', 'direct')", name="send_mode_valid"),
    )
    op.create_index("ix_shared_mailbox_members_user_id", "shared_mailbox_members", ["user_id"])
    op.create_table(
        "shared_mailbox_managers",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("granted_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("granted_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "shared_mailbox_outgoing",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("mailbox_id", sa.Uuid(), sa.ForeignKey("shared_mailboxes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("author_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("source_message_id", sa.Text()),
        sa.Column("source_subject", sa.String(500)),
        sa.Column("source_from", sa.String(320)),
        sa.Column("to_addresses", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("cc_addresses", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("bcc_addresses", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("subject", sa.String(500), nullable=False, server_default=""),
        sa.Column("body", sa.Text(), nullable=False, server_default=""),
        sa.Column("attachments", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("decided_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.Column("decision_note", sa.String(2000)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('pending', 'sending', 'sent', 'rejected', 'cancelled')", name="status_valid"),
        sa.CheckConstraint("kind IN ('new', 'reply', 'reply_all', 'forward')", name="kind_valid"),
    )
    op.create_index("ix_shared_mailbox_outgoing_mailbox_id", "shared_mailbox_outgoing", ["mailbox_id"])
    op.create_index("ix_shared_mailbox_outgoing_author_id", "shared_mailbox_outgoing", ["author_id"])
    op.create_index("ix_shared_mailbox_outgoing_status", "shared_mailbox_outgoing", ["status"])


def downgrade():
    op.drop_table("shared_mailbox_outgoing")
    op.drop_table("shared_mailbox_managers")
    op.drop_table("shared_mailbox_members")
    op.drop_table("shared_mailboxes")
