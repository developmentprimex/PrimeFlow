"""Restore starts moved out of the current week by the December 10 Short confirmation."""

import logging

from alembic import op
import sqlalchemy as sa


revision = "0246_restore_short_start_dates"
down_revision = "0245_nt_reporting_points"
branch_labels = None
depends_on = None


def upgrade():
    result = op.get_bind().execute(sa.text("""
        WITH incident AS MATERIALIZED (
            SELECT event.id, event.entity_id, event.created_at,
                   CAST(event.before ->> 'value' AS timestamptz) AS previous_start,
                   CAST(event.after ->> 'value' AS timestamptz) AS moved_start
            FROM audit_logs AS event
            JOIN users AS actor ON actor.id = event.actor_user_id
            WHERE event.entity_type = 'task'
              AND event.action = 'task.start_date_changed'
              AND event.after ->> 'reason_code' = 'WEEKLY_PLANNING'
              AND actor.full_name = 'Laurent Hoxha'
              AND event.created_at >= TIMESTAMPTZ '2026-12-10 16:07:00+01:00'
              AND event.created_at < TIMESTAMPTZ '2026-12-10 16:09:00+01:00'
              AND pg_input_is_valid(event.before ->> 'value', 'timestamp with time zone')
              AND pg_input_is_valid(event.after ->> 'value', 'timestamp with time zone')
        ), restored AS (
            UPDATE tasks AS task
            SET start_date = incident.previous_start, updated_at = now()
            FROM incident
            WHERE task.id = incident.entity_id
              AND task.is_active
              AND task.start_date = incident.moved_start
              AND incident.previous_start < TIMESTAMPTZ '2026-12-14 00:00:00+01:00'
              AND incident.moved_start >= TIMESTAMPTZ '2026-12-14 00:00:00+01:00'
              AND incident.moved_start < TIMESTAMPTZ '2026-12-19 00:00:00+01:00'
              AND NOT EXISTS (
                  SELECT 1 FROM audit_logs AS later
                  WHERE later.entity_type = 'task'
                    AND later.entity_id = task.id
                    AND later.action = 'task.start_date_changed'
                    AND (later.created_at, later.id) > (incident.created_at, incident.id)
              )
            RETURNING task.id, incident.moved_start, task.start_date
        )
        INSERT INTO audit_logs (id, entity_type, entity_id, action, before, after, created_at)
        SELECT gen_random_uuid(), 'task', id, 'task.start_date_changed',
               jsonb_build_object('field', 'start_date', 'value', moved_start),
               jsonb_build_object('field', 'start_date', 'value', start_date,
                                  'day', (now() AT TIME ZONE 'Europe/Tirane')::date,
                                  'reason', 'Rikthimi i nisjes para konfirmimit të Short'), now()
        FROM restored
        RETURNING entity_id, before ->> 'value' AS moved_start, after ->> 'value' AS restored_start
    """))
    rows = result.all()
    logger = logging.getLogger("alembic.runtime.migration")
    logger.info("Short start-date recovery restored %s tasks.", len(rows))
    for task_id, moved_start, restored_start in rows:
        logger.info("Restored Short start date for task %s: %s -> %s", task_id, moved_start, restored_start)


def downgrade():
    # Restored historical values remain correct when application code is rolled back.
    pass
