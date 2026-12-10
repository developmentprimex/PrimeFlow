"""Editable Mira instructions with version history."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0244_mira_prompt_versions"
down_revision = "0243_mira_note_placements"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "mira_prompt_versions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("key", sa.String(40), nullable=False),
        sa.Column("text", sa.Text()),
        sa.Column("rules", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("note", sa.String(300)),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_mira_prompt_versions_key", "mira_prompt_versions", ["key", "created_at"])


def downgrade():
    op.drop_index("ix_mira_prompt_versions_key", table_name="mira_prompt_versions")
    op.drop_table("mira_prompt_versions")
