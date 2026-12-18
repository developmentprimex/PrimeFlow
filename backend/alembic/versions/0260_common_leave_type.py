"""Store the kind of special leave recorded in Common View."""

import sqlalchemy as sa
from alembic import op

revision = "0260_common_leave_type"
down_revision = "0259_ga_discord_sent_messages"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("common_entries", sa.Column("leave_type", sa.String(32)))


def downgrade():
    op.drop_column("common_entries", "leave_type")
