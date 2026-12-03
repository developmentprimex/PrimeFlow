"""Track the last processed inbox interval for each mailbox."""

import sqlalchemy as sa
from alembic import op

revision = "0231_mailbox_sync_checkpoint"
down_revision = "0230_daily_rlz_reason_pause"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "mailbox_sync_checkpoints",
        sa.Column("source", sa.String(16), primary_key=True),
        sa.Column("processed_until", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("mailbox_sync_checkpoints")
