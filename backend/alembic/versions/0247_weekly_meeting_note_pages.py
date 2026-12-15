"""Give each weekly meeting series a shared notes page."""

from alembic import op
import sqlalchemy as sa


revision = "0247_weekly_meeting_note_pages"
down_revision = "0246_restore_short_start_dates"
branch_labels = None
depends_on = None

WEEKLY_TITLE = r"(^|[[:space:]_])weekly([[:space:]_]|$)"


def upgrade():
    op.add_column("meetings", sa.Column("note_page_manually_set", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("meeting_note_pages", sa.Column("weekly_series_key", sa.Text()))
    op.create_unique_constraint("uq_meeting_note_pages_weekly_series", "meeting_note_pages", ["weekly_series_key"])
    op.execute("""
        CREATE FUNCTION weekly_meeting_title_key(title text) RETURNS text
        LANGUAGE sql IMMUTABLE STRICT AS $$
            SELECT lower(btrim(regexp_replace(title, '[[:space:]_]+', ' ', 'g')));
        $$;
    """)
    op.execute(f"""
        CREATE FUNCTION assign_weekly_meeting_note_page() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE
            title_key text;
            series_key text;
            resolved_client_id uuid;
            resolved_client_name text;
            matching_clients uuid[];
            named_clients uuid[];
            matching_pages uuid[];
        BEGIN
            IF TG_OP = 'UPDATE' AND NEW.note_page_id IS DISTINCT FROM OLD.note_page_id THEN
                NEW.note_page_manually_set := true;
            END IF;
            IF NEW.note_page_manually_set OR NEW.note_page_id IS NOT NULL
               OR NEW.paired_external_meeting_id IS NOT NULL OR NEW.pre_external_meeting_id IS NOT NULL
               OR (NEW.recurrence_type IS DISTINCT FROM 'weekly' AND NEW.title !~* '{WEEKLY_TITLE}') THEN
                RETURN NEW;
            END IF;

            title_key := weekly_meeting_title_key(NEW.title);
            resolved_client_id := NEW.client_id;
            IF resolved_client_id IS NULL AND nullif(btrim(NEW.client_name), '') IS NOT NULL THEN
                SELECT id, name INTO resolved_client_id, resolved_client_name
                FROM meeting_clients WHERE name_key = lower(btrim(NEW.client_name));
                IF NOT FOUND THEN
                    RETURN NEW;
                END IF;
            ELSIF resolved_client_id IS NULL AND NEW.meeting_type = 'external' THEN
                -- Import can omit the client. Require a unique same-title page owner,
                -- identified by the title prefix or by a meeting in the same department.
                SELECT array_agg(DISTINCT page.client_id),
                    array_agg(DISTINCT page.client_id) FILTER (
                        WHERE starts_with(title_key, weekly_meeting_title_key(client.name) || ' ')
                    )
                INTO matching_clients, named_clients
                FROM meeting_note_pages AS page
                JOIN meeting_clients AS client ON client.id = page.client_id
                WHERE weekly_meeting_title_key(page.title) = title_key
                  AND (
                      starts_with(title_key, weekly_meeting_title_key(client.name) || ' ')
                      OR EXISTS (
                          SELECT 1 FROM meetings AS member
                          WHERE member.note_page_id = page.id AND member.department_id = NEW.department_id
                            AND member.meeting_type = 'external'
                            AND weekly_meeting_title_key(member.title) = title_key
                      )
                  );
                matching_clients := coalesce(named_clients, matching_clients);
                IF cardinality(matching_clients) = 1 THEN
                    SELECT id, name INTO resolved_client_id, resolved_client_name
                    FROM meeting_clients WHERE id = matching_clients[1];
                END IF;
            END IF;

            series_key := CASE WHEN resolved_client_id IS NOT NULL THEN 'client:' || resolved_client_id::text
                ELSE 'department:' || NEW.department_id::text || ':' || NEW.meeting_type END || ':' || title_key;
            SELECT id INTO NEW.note_page_id FROM meeting_note_pages WHERE weekly_series_key = series_key;
            IF NOT FOUND THEN
                SELECT array_agg(page.id) INTO matching_pages FROM meeting_note_pages AS page
                WHERE page.weekly_series_key IS NULL
                  AND page.client_id IS NOT DISTINCT FROM resolved_client_id
                  AND weekly_meeting_title_key(page.title) = title_key
                  AND (resolved_client_id IS NOT NULL OR (
                      EXISTS (
                          SELECT 1 FROM meetings AS member WHERE member.note_page_id = page.id
                            AND member.department_id = NEW.department_id AND member.meeting_type = NEW.meeting_type
                      ) AND NOT EXISTS (
                          SELECT 1 FROM meetings AS member WHERE member.note_page_id = page.id
                            AND (member.department_id <> NEW.department_id OR member.meeting_type <> NEW.meeting_type)
                      )
                  ));
                IF cardinality(matching_pages) > 1 THEN
                    RETURN NEW;
                ELSIF cardinality(matching_pages) = 1 THEN
                    NEW.note_page_id := matching_pages[1];
                ELSE
                    INSERT INTO meeting_note_pages (id, title, client_id, weekly_series_key)
                    VALUES (gen_random_uuid(), btrim(NEW.title), resolved_client_id, series_key)
                    ON CONFLICT ON CONSTRAINT uq_meeting_note_pages_weekly_series DO NOTHING
                    RETURNING id INTO NEW.note_page_id;
                    IF NOT FOUND THEN
                        SELECT id INTO NEW.note_page_id FROM meeting_note_pages WHERE weekly_series_key = series_key;
                    END IF;
                END IF;
            END IF;
            IF NEW.client_id IS NULL AND resolved_client_id IS NOT NULL THEN
                NEW.client_id := resolved_client_id;
                NEW.client_name := resolved_client_name;
            END IF;
            RETURN NEW;
        END;
        $$;
    """)
    op.execute("""
        CREATE TRIGGER assign_weekly_meeting_note_page
        BEFORE INSERT OR UPDATE OF title, recurrence_type, note_page_id ON meetings
        FOR EACH ROW EXECUTE FUNCTION assign_weekly_meeting_note_page()
    """)
    # Pass older meetings through the same assignment rule, with known clients first
    # so imported occurrences can reuse the resulting pages.
    for condition in ("IS NOT NULL", "IS NULL"):
        op.execute(f"""
            UPDATE meetings SET title = title
            WHERE note_page_id IS NULL AND client_id {condition}
              AND paired_external_meeting_id IS NULL AND pre_external_meeting_id IS NULL
              AND (recurrence_type = 'weekly' OR title ~* '{WEEKLY_TITLE}')
        """)


def downgrade():
    # Keep shared pages and saved links, including later manual selections.
    op.execute("DROP TRIGGER assign_weekly_meeting_note_page ON meetings")
    op.execute("DROP FUNCTION assign_weekly_meeting_note_page()")
    op.execute("DROP FUNCTION weekly_meeting_title_key(text)")
    op.drop_constraint("uq_meeting_note_pages_weekly_series", "meeting_note_pages", type_="unique")
    op.drop_column("meeting_note_pages", "weekly_series_key")
    op.drop_column("meetings", "note_page_manually_set")
