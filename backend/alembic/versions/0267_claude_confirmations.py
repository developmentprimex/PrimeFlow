"""Per-recipient confirmation for each version of a Claude assignment."""
from alembic import op
import sqlalchemy as sa

revision = "0267_claude_confirmations"
down_revision = "0266_auth_factors"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "claude_confirmations",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("item_id", sa.Uuid(), primary_key=True),
        sa.Column("version", sa.String(64), primary_key=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    # The old shared click did not confirm understanding. Preserve the historical columns
    # for rollback instead of converting it to confirmations for other people.
    op.add_column("ga_notes", sa.Column("claude_confirmed_at", sa.DateTime(timezone=True)))
    op.add_column("ga_notes", sa.Column("claude_confirmed_by", sa.Uuid()))


def downgrade():
    op.drop_column("ga_notes", "claude_confirmed_by")
    op.drop_column("ga_notes", "claude_confirmed_at")
    op.drop_table("claude_confirmations")
