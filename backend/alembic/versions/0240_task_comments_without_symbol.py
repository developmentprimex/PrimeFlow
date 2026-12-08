"""Record task comments for M1 even when the symbol is empty."""

from alembic import op


revision = "0240_task_comments_no_symbol"
down_revision = "0239_mailbox_email_rules"
branch_labels = None
depends_on = None


def _replace_trigger_function(*, include_unmarked: bool) -> None:
    marker_condition = "" if include_unmarked else " OR btrim(marker) = ''"
    op.execute(f"""
        CREATE OR REPLACE FUNCTION record_task_symbol_comment_event() RETURNS trigger AS $$
        DECLARE
            new_comment text := btrim(coalesce(NEW.one_h_marker_comment, ''));
            marker text := coalesce(NEW.one_h_marker, '');
        BEGIN
            IF new_comment = ''{marker_condition} THEN
                RETURN NEW;
            END IF;
            IF TG_OP = 'UPDATE' THEN
                IF new_comment = btrim(coalesce(OLD.one_h_marker_comment, '')) THEN
                    RETURN NEW;
                END IF;
            END IF;
            INSERT INTO task_symbol_comment_events (task_id, marker, comment, created_at)
            VALUES (NEW.id, marker, new_comment, statement_timestamp());
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql
    """)


def upgrade() -> None:
    # Wait for task writes using the old trigger before taking the backfill snapshot.
    op.execute("LOCK TABLE tasks IN SHARE ROW EXCLUSIVE MODE")
    _replace_trigger_function(include_unmarked=True)
    # The inbox retains one receipt per recipient. Use the latest matching
    # receipt per task and keep the original comment and discussion times.
    op.execute("""
        INSERT INTO task_symbol_comment_events (task_id, marker, comment, created_at, discussed_at)
        SELECT DISTINCT ON (t.id) t.id, '', i.comment, i.comment_created_at, t.marker_discussed_at
        FROM task_marker_comment_inbox i
        JOIN tasks t ON t.id = i.task_id
        WHERE coalesce(t.one_h_marker, '') = ''
          AND i.marker = ''
          AND i.comment = btrim(coalesce(t.one_h_marker_comment, ''))
          AND i.comment <> ''
          AND i.comment_created_at IS NOT NULL
          AND NOT EXISTS (
              SELECT 1 FROM task_symbol_comment_events e
              WHERE e.task_id = i.task_id AND e.comment = i.comment
          )
        ORDER BY t.id, i.updated_at DESC, i.id
    """)


def downgrade() -> None:
    _replace_trigger_function(include_unmarked=False)
