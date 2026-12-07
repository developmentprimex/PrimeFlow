"""Add shared meeting note pages and session-specific edit history."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0238_meeting_note_pages"
down_revision = "0237_px_short_note_schedule_text"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "meeting_note_pages",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("client_id", sa.Uuid(), sa.ForeignKey("meeting_clients.id", ondelete="CASCADE")),
    )
    op.create_index("ix_meeting_note_pages_client_id", "meeting_note_pages", ["client_id"])
    op.add_column("meetings", sa.Column("note_page_id", sa.Uuid()))
    op.create_foreign_key("fk_meetings_note_page", "meetings", "meeting_note_pages", ["note_page_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_meetings_note_page_id", "meetings", ["note_page_id"])
    op.create_table(
        "meeting_note_changes",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("note_id", sa.Uuid(), sa.ForeignKey("meeting_notes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("page_id", sa.Uuid(), sa.ForeignKey("meeting_note_pages.id", ondelete="CASCADE"), nullable=False),
        sa.Column("meeting_id", sa.Uuid(), sa.ForeignKey("meetings.id", ondelete="SET NULL")),
        sa.Column("meeting_title", sa.String(200), nullable=False),
        sa.Column("occurrence_date", sa.Date(), nullable=False),
        sa.Column("changed_fields", postgresql.ARRAY(sa.String()), nullable=False),
        sa.Column("author_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_meeting_note_changes_note_id", "meeting_note_changes", ["note_id"])


def downgrade():
    op.drop_table("meeting_note_changes")
    op.drop_index("ix_meetings_note_page_id", table_name="meetings")
    op.drop_constraint("fk_meetings_note_page", "meetings", type_="foreignkey")
    op.drop_column("meetings", "note_page_id")
    op.drop_table("meeting_note_pages")
