"""Store the Discord messages written by GA's own accounts (ga_discord_sent)."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0259_ga_discord_sent_messages"
down_revision = "0258_ga_new_discord_link"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "ga_discord_sent_messages",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("guild_id", sa.String(32), nullable=False),
        sa.Column("channel_id", sa.String(32), nullable=False),
        sa.Column("parent_channel_id", sa.String(32)),
        sa.Column("channel_name", sa.String(200), nullable=False, server_default=""),
        sa.Column("author_discord_id", sa.String(32), nullable=False),
        sa.Column("author_name", sa.String(200), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("edited_at", sa.DateTime(timezone=True)),
        sa.Column("content", sa.Text(), nullable=False, server_default=""),
        sa.Column("jump_url", sa.String(300), nullable=False),
        sa.Column("attachments", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("reply_to_message_id", sa.String(32)),
        sa.Column("stored_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_ga_discord_sent_created_at", "ga_discord_sent_messages", ["created_at"])
    op.create_index("ix_ga_discord_sent_reply", "ga_discord_sent_messages", ["reply_to_message_id"])
    op.create_index("ix_ga_discord_mentions_reply", "ga_discord_mentions", ["reply_to_message_id"])


def downgrade():
    op.drop_index("ix_ga_discord_mentions_reply", table_name="ga_discord_mentions")
    op.drop_table("ga_discord_sent_messages")
