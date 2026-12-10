"""Track where each Mira meeting point was placed (BZ i shënimeve)."""

from alembic import op
import sqlalchemy as sa

revision = "0243_mira_note_placements"
down_revision = "0242_meeting_bz_review"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "mira_note_placements",
        sa.Column("item_id", sa.Uuid(), sa.ForeignKey("mira_memory_items.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("kind", sa.String(20)),
        sa.Column("source", sa.String(10)),
        sa.Column("task_id", sa.Uuid(), sa.ForeignKey("tasks.id", ondelete="SET NULL")),
        sa.Column("ga_note_id", sa.Uuid(), sa.ForeignKey("ga_notes.id", ondelete="SET NULL")),
        sa.Column("evidence", sa.Text()),
        sa.Column("placed_by_user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("placed_at", sa.DateTime(timezone=True)),
        sa.Column("checked_at", sa.DateTime(timezone=True)),
    )


def downgrade():
    op.drop_table("mira_note_placements")
