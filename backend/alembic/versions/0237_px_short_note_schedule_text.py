"""Keep the original Short schedule inside existing editable PX Note text."""
from alembic import op

revision = "0237_px_short_note_schedule_text"
down_revision = "0236_weekly_short_confirmation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        WITH dates AS (
            SELECT note.id,
                   note.start_date AT TIME ZONE 'Europe/Budapest' AS start_local,
                   note.due_date AT TIME ZONE 'Europe/Budapest' AS due_local
            FROM ga_notes AS note
            WHERE note.due_date IS NOT NULL AND EXISTS (
                SELECT 1 FROM weekly_planner_short_selections AS selection
                WHERE selection.kind = 'px_note' AND selection.reference_id = note.id
            )
        )
        UPDATE ga_notes AS note
        SET content = note.content || chr(10) || chr(10) || concat_ws(chr(10),
            CASE WHEN note.content !~* '(^|\\n)Start:' THEN
                'Start: ' || to_char(dates.start_local, 'DD.MM.YYYY AM')
            END,
            CASE WHEN note.content !~* '(^|\\n)Due:' THEN
                'Due: ' || to_char(dates.due_local, 'DD.MM.YYYY AM')
            END
        )
        FROM dates
        WHERE note.id = dates.id AND (note.content !~* '(^|\\n)Start:' OR note.content !~* '(^|\\n)Due:')
    """)


def downgrade() -> None:
    # The rows are editable note content after upgrade.
    pass
