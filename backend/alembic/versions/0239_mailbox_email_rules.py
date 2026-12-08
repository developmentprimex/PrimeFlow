"""Store editable rules for excluding mailbox messages before import."""

from alembic import op
import sqlalchemy as sa

revision = "0239_mailbox_email_rules"
down_revision = "0238_meeting_note_pages"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "mailbox_email_rules",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("category", sa.String(32), nullable=False),
        sa.Column("sender_address", sa.String(254)),
        sa.Column("subject_text", sa.String(255)),
        sa.Column("subject_mode", sa.String(16)),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.CheckConstraint("sender_address IS NOT NULL OR subject_text IS NOT NULL", name="has_condition"),
        sa.CheckConstraint(
            "(subject_text IS NULL AND subject_mode IS NULL) OR "
            "(subject_text IS NOT NULL AND subject_mode IS NOT NULL AND subject_mode IN ('starts_with', 'contains'))",
            name="subject_condition",
        ),
    )


def downgrade() -> None:
    op.drop_table("mailbox_email_rules")
