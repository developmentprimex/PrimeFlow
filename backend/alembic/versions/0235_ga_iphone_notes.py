"""Store iPhone Notes in a private schema."""
from alembic import op
import sqlalchemy as sa

revision = "0235_ga_iphone_notes"
down_revision = "0234_merge_mailbox_m2_reviews"
branch_labels = None
depends_on = None

SCHEMA = "ga_iphone_notes"


def upgrade() -> None:
    op.execute("CREATE SCHEMA ga_iphone_notes")
    op.execute("REVOKE ALL ON SCHEMA ga_iphone_notes FROM PUBLIC")
    op.create_table(
        "notes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("folder", sa.String(200), nullable=False),
        sa.Column("title", sa.String(320), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("modified_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_sync_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(4), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_notes")),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE", name=op.f("fk_notes_owner_id_users")),
        sa.UniqueConstraint("owner_id", "folder", "title", "created_at", name="uq_ga_iphone_note_source"),
        sa.CheckConstraint("status IN ('SEEN', 'DONE')", name=op.f("ck_notes_ga_iphone_note_status")),
        schema=SCHEMA,
    )
    op.create_index("ix_ga_iphone_note_owner_changed", "notes", ["owner_id", "changed_at"], schema=SCHEMA)
    op.execute("REVOKE ALL ON TABLE ga_iphone_notes.notes FROM PUBLIC")
    # Defense in depth for broad read-only roles such as pg_read_all_data.
    op.execute("ALTER TABLE ga_iphone_notes.notes ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_table("notes", schema=SCHEMA)
    op.execute("DROP SCHEMA ga_iphone_notes")
