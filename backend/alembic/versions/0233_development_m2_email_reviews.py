"""Persist review actions on original IT emails in Development M2."""

import sqlalchemy as sa
from alembic import op

revision = "0233_dev_m2_email_reviews"
down_revision = "0232_block_130_email_recipient"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "development_m2_email_reviews",
        sa.Column("message_id", sa.String(1024), primary_key=True),
        sa.Column("is_discussed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_closed", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade():
    op.drop_table("development_m2_email_reviews")
