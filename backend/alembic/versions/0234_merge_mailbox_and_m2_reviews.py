"""Merge the mailbox checkpoint and Development M2 review migration branches."""

revision = "0234_merge_mailbox_m2_reviews"
down_revision = ("0231_mailbox_sync_checkpoint", "0233_dev_m2_email_reviews")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
