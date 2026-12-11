"""Store PX holidays and identify holiday entries synced from Microsoft."""

import sqlalchemy as sa
from alembic import op


revision = "0248_calendar_holidays"
down_revision = "0247_weekly_meeting_note_pages"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TYPE common_category ADD VALUE IF NOT EXISTS 'PX Holiday'")
    op.add_column("common_entries", sa.Column("calendar_event_id", sa.Text(), nullable=True))
    op.create_unique_constraint(
        "uq_common_entry_calendar_day", "common_entries", ["calendar_event_id", "entry_date"]
    )


def downgrade():
    op.execute("""
        UPDATE common_entries
        SET category = 'Annual Leave',
            description = left(concat_ws(E'\\n', '[ALL_USERS]', 'Date: ' || entry_date, '(Full day)', title, description), 8000)
        WHERE category = 'PX Holiday'
    """)
    op.drop_constraint("uq_common_entry_calendar_day", "common_entries", type_="unique")
    op.drop_column("common_entries", "calendar_event_id")
