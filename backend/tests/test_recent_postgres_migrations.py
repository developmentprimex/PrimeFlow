import os
import unittest
from unittest.mock import patch

from alembic.migration import MigrationContext
from alembic.operations import Operations
import sqlalchemy as sa

from tests.test_migration_graph import migration_scripts


class RecentPostgresMigrationTests(unittest.TestCase):
    @unittest.skipUnless(os.getenv("MIGRATION_TEST_DATABASE_URL"), "Requires disposable PostgreSQL")
    def test_weekly_meetings_share_pages_and_keep_manual_choices(self):
        url = sa.make_url(os.environ["MIGRATION_TEST_DATABASE_URL"])
        if url.host not in {"127.0.0.1", "localhost"} or url.database != "primeflow_migration_test":
            self.fail("Use a disposable local primeflow_migration_test database.")
        engine = sa.create_engine(url)
        self.addCleanup(engine.dispose)
        with engine.connect() as connection:
            connection.exec_driver_sql("""
                CREATE FUNCTION pg_temp.fixture_uuid(number integer) RETURNS uuid LANGUAGE sql AS $$
                    SELECT lpad(number::text, 32, '0')::uuid;
                $$
            """)
            connection.exec_driver_sql("CREATE TABLE meeting_clients (id uuid PRIMARY KEY, name text, name_key text)")
            connection.exec_driver_sql("""
                CREATE TABLE meeting_note_pages (
                    id uuid PRIMARY KEY, client_id uuid REFERENCES meeting_clients, title text)
            """)
            connection.exec_driver_sql("""
                CREATE TABLE meetings (
                    id integer PRIMARY KEY, title text NOT NULL, meeting_type text NOT NULL,
                    recurrence_type text, department_id uuid NOT NULL, paired_external_meeting_id uuid,
                    pre_external_meeting_id uuid, client_id uuid REFERENCES meeting_clients, client_name text,
                    note_page_id uuid REFERENCES meeting_note_pages)
            """)
            connection.exec_driver_sql("""
                INSERT INTO meeting_clients VALUES
                    (pg_temp.fixture_uuid(1), 'VS', 'vs'),
                    (pg_temp.fixture_uuid(2), 'Other', 'other')
            """)
            connection.exec_driver_sql("""
                INSERT INTO meeting_note_pages VALUES
                    (pg_temp.fixture_uuid(1), pg_temp.fixture_uuid(1), 'VS_WEEKLY MEETING_13:30'),
                    (pg_temp.fixture_uuid(2), pg_temp.fixture_uuid(1), 'Manual page')
            """)
            connection.exec_driver_sql("""
                INSERT INTO meetings
                    (id, title, meeting_type, recurrence_type, department_id, client_id, note_page_id)
                VALUES
                    (1, 'VS_WEEKLY MEETING_13:30', 'external', NULL, pg_temp.fixture_uuid(1),
                     pg_temp.fixture_uuid(1), pg_temp.fixture_uuid(1)),
                    (2, ' vs weekly meeting 13:30 ', 'external', NULL, pg_temp.fixture_uuid(1), NULL, NULL),
                    (3, 'VS_WEEKLY MEETING_13:30', 'external', NULL, pg_temp.fixture_uuid(1),
                     pg_temp.fixture_uuid(1), pg_temp.fixture_uuid(2)),
                    (4, 'VS_WEEKLY MEETING_13:30', 'external', NULL, pg_temp.fixture_uuid(1),
                     pg_temp.fixture_uuid(2), NULL),
                    (5, 'Production Review', 'internal', 'weekly', pg_temp.fixture_uuid(1), NULL, NULL),
                    (6, 'Production_review', 'internal', 'weekly', pg_temp.fixture_uuid(1), NULL, NULL),
                    (7, 'Production Review', 'internal', 'weekly', pg_temp.fixture_uuid(2), NULL, NULL),
                    (8, 'Production Review', 'internal', NULL, pg_temp.fixture_uuid(1), NULL, NULL)
            """)
            connection.exec_driver_sql("""
                INSERT INTO meetings (id, title, meeting_type, recurrence_type, department_id, paired_external_meeting_id)
                VALUES (9, 'VS_WEEKLY MEETING_13:30', 'internal', 'weekly', pg_temp.fixture_uuid(1), pg_temp.fixture_uuid(1))
            """)

            def saved_meeting(meeting_id):
                return connection.execute(sa.text("""
                    SELECT client_id, client_name, note_page_id FROM meetings WHERE id = :id
                """), {"id": meeting_id}).one()

            migration = migration_scripts().get_revision("0247_weekly_meeting_note_pages").module
            with patch.object(migration, "op", Operations(MigrationContext.configure(connection))):
                migration.upgrade()
                vs_page = connection.exec_driver_sql("SELECT pg_temp.fixture_uuid(1)").scalar_one()
                manual_page = connection.exec_driver_sql("SELECT pg_temp.fixture_uuid(2)").scalar_one()
                self.assertEqual(saved_meeting(2), (vs_page, "VS", vs_page))
                self.assertEqual(saved_meeting(3).note_page_id, manual_page)
                self.assertIsNotNone(saved_meeting(4).note_page_id)
                self.assertNotEqual(saved_meeting(4).note_page_id, vs_page)
                department_page = saved_meeting(5).note_page_id
                self.assertIsNotNone(department_page)
                self.assertEqual(saved_meeting(6).note_page_id, department_page)
                self.assertNotEqual(saved_meeting(7).note_page_id, department_page)
                self.assertIsNone(saved_meeting(8).note_page_id)
                self.assertIsNone(saved_meeting(9).note_page_id)

                connection.exec_driver_sql("""
                    INSERT INTO meetings (id, title, meeting_type, department_id)
                    VALUES (10, 'VS Weekly Meeting 13:30', 'external', pg_temp.fixture_uuid(1))
                """)
                self.assertEqual(saved_meeting(10).note_page_id, vs_page)
                connection.exec_driver_sql("UPDATE meetings SET note_page_id = pg_temp.fixture_uuid(2) WHERE id = 10")
                self.assertEqual(saved_meeting(10).note_page_id, manual_page)
                connection.exec_driver_sql("UPDATE meetings SET note_page_id = NULL WHERE id = 10")
                connection.exec_driver_sql("UPDATE meetings SET title = upper(title) WHERE id = 10")
                self.assertIsNone(saved_meeting(10).note_page_id)

                connection.exec_driver_sql("UPDATE meetings SET recurrence_type = 'weekly' WHERE id = 8")
                self.assertEqual(saved_meeting(8).note_page_id, department_page)
                migration.downgrade()
                self.assertEqual(saved_meeting(2).note_page_id, vs_page)

    @unittest.skipUnless(os.getenv("MIGRATION_TEST_DATABASE_URL"), "Requires disposable PostgreSQL")
    def test_short_recovery_restores_only_untouched_starts_from_the_confirmation(self):
        url = sa.make_url(os.environ["MIGRATION_TEST_DATABASE_URL"])
        if url.host not in {"127.0.0.1", "localhost"} or url.database != "primeflow_migration_test":
            self.fail("Use a disposable local primeflow_migration_test database.")
        engine = sa.create_engine(url)
        self.addCleanup(engine.dispose)
        with engine.connect() as connection:
            connection.exec_driver_sql("CREATE TABLE users (id integer PRIMARY KEY, full_name text)")
            connection.exec_driver_sql("""CREATE TABLE tasks (
                id integer PRIMARY KEY, start_date timestamptz, updated_at timestamptz, is_active boolean)""")
            connection.exec_driver_sql("""CREATE TABLE audit_logs (
                id uuid PRIMARY KEY, actor_user_id integer, entity_type text, entity_id integer,
                action text, before jsonb, after jsonb, created_at timestamptz)""")
            connection.exec_driver_sql("INSERT INTO users VALUES (1, 'Laurent Hoxha')")
            connection.exec_driver_sql("""INSERT INTO tasks
                SELECT task_id, '2026-12-14 07:00+00', now(), true FROM generate_series(1, 6) AS task_id""")
            connection.exec_driver_sql("""INSERT INTO audit_logs
                SELECT gen_random_uuid(), 1, 'task', id, 'task.start_date_changed',
                       jsonb_build_object('value', CASE id
                           WHEN 5 THEN '2026-12-15T07:00:00+00:00'
                           WHEN 6 THEN 'invalid' ELSE '2026-12-10T12:00:00+00:00' END),
                       jsonb_build_object('value', '2026-12-14T07:00:00+00:00',
                           'reason_code', CASE id WHEN 3 THEN 'OTHER' ELSE 'WEEKLY_PLANNING' END),
                       CASE id WHEN 4 THEN TIMESTAMPTZ '2026-12-10 15:40+00'
                               ELSE TIMESTAMPTZ '2026-12-10 15:08+00' END
                FROM tasks""")
            connection.exec_driver_sql("""INSERT INTO audit_logs VALUES (
                gen_random_uuid(), 1, 'task', 2, 'task.start_date_changed', '{}', '{}', '2026-12-10 15:15+00')""")

            migration = migration_scripts().get_revision("0246_restore_short_start_dates").module
            with patch.object(migration, "op", Operations(MigrationContext.configure(connection))):
                migration.upgrade()
                migration.upgrade()

            self.assertEqual(connection.exec_driver_sql("""SELECT id FROM tasks
                WHERE start_date = TIMESTAMPTZ '2026-12-10 12:00+00'""").scalars().all(), [1])
            self.assertEqual(connection.exec_driver_sql("""SELECT entity_id FROM audit_logs
                WHERE after ->> 'reason' = 'Rikthimi i nisjes para konfirmimit të Short'""").scalars().all(), [1])

    @unittest.skipUnless(os.getenv("MIGRATION_TEST_DATABASE_URL"), "Requires disposable PostgreSQL")
    def test_bz_review_upgrade_keeps_meeting_sessions_separate(self):
        url = sa.make_url(os.environ["MIGRATION_TEST_DATABASE_URL"])
        if url.host not in {"127.0.0.1", "localhost"} or url.database != "primeflow_migration_test":
            self.fail("Use a disposable local primeflow_migration_test database.")

        engine = sa.create_engine(url)
        self.addCleanup(engine.dispose)
        with engine.connect() as connection:
            connection.exec_driver_sql("CREATE TABLE meetings (id uuid PRIMARY KEY)")
            connection.exec_driver_sql("CREATE TABLE primeflow_report_delivery_runs (id uuid PRIMARY KEY)")
            meeting_id = "01234567-0000-4000-8000-0123456789ab"
            connection.execute(sa.text("INSERT INTO meetings VALUES (:meeting)"), {"meeting": meeting_id})
            scripts = migration_scripts()
            steps = scripts._upgrade_revs("0242_meeting_bz_review", "0241_meeting_session_summary")
            self.assertEqual([step.revision.revision for step in steps], ["0242_meeting_bz_review"])
            migration = steps[0].revision.module
            with patch.object(migration, "op", Operations(MigrationContext.configure(connection))):
                migration.upgrade()
                for day in ("2026-12-08", "2026-12-15"):
                    connection.execute(sa.text(
                        "INSERT INTO meeting_bz_reviews (meeting_id, occurrence_date, events) "
                        "VALUES (:meeting, :day, CAST(:events AS jsonb))"
                    ), {"meeting": meeting_id, "day": day, "events": "[]"})
                self.assertEqual(connection.scalar(sa.text("SELECT count(*) FROM meeting_bz_reviews")), 2)
                connection.execute(sa.text("DELETE FROM meetings WHERE id = :meeting"), {"meeting": meeting_id})
                self.assertEqual(connection.scalar(sa.text("SELECT count(*) FROM meeting_bz_reviews")), 0)
                migration.downgrade()
                self.assertFalse(sa.inspect(connection).has_table("meeting_bz_reviews"))

    @unittest.skipUnless(os.getenv("MIGRATION_TEST_DATABASE_URL"), "Requires disposable PostgreSQL")
    def test_short_note_schedule_preserves_editable_text(self):
        url = sa.make_url(os.environ["MIGRATION_TEST_DATABASE_URL"])
        if url.host not in {"127.0.0.1", "localhost"} or url.database != "primeflow_migration_test":
            self.fail("Use a disposable local primeflow_migration_test database.")

        engine = sa.create_engine(url)
        self.addCleanup(engine.dispose)
        with engine.connect() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE ga_notes (id integer PRIMARY KEY, content text NOT NULL, "
                "start_date timestamptz, due_date timestamptz)"
            )
            connection.exec_driver_sql(
                "CREATE TABLE weekly_planner_short_selections (kind text NOT NULL, reference_id integer NOT NULL)"
            )
            connection.exec_driver_sql(
                "INSERT INTO ga_notes VALUES "
                "(1, 'Selected', '2026-12-06 23:30+00', '2026-12-07 12:00+00'), "
                "(2, 'Edited' || chr(10) || 'Start: manual', '2026-12-07 07:00+00', '2026-12-07 10:00+00'), "
                "(3, 'Unselected', '2026-12-07 07:00+00', '2026-12-07 10:00+00'), "
                "(4, 'Undated', NULL, NULL)"
            )
            connection.exec_driver_sql(
                "INSERT INTO weekly_planner_short_selections VALUES ('px_note', 1), ('px_note', 2), "
                "('px_jav', 3), ('px_note', 4)"
            )

            migration = migration_scripts().get_revision("0237_px_short_note_schedule_text").module
            operations = Operations(MigrationContext.configure(connection))
            with patch.object(migration, "op", operations):
                migration.upgrade()
                migration.upgrade()

            self.assertEqual(connection.exec_driver_sql("SELECT content FROM ga_notes ORDER BY id").scalars().all(), [
                "Selected\n\nStart: 07.12.2026 AM\nDue: 07.12.2026 PM",
                "Edited\nStart: manual\n\nDue: 07.12.2026 AM",
                "Unselected",
                "Undated",
            ])

    @unittest.skipUnless(os.getenv("MIGRATION_TEST_DATABASE_URL"), "Requires disposable PostgreSQL")
    def test_recipient_cleanup_and_email_reviews_upgrade_on_postgresql(self):
        url = sa.make_url(os.environ["MIGRATION_TEST_DATABASE_URL"])
        if url.host not in {"127.0.0.1", "localhost"} or url.database != "primeflow_migration_test":
            self.fail("Use a disposable local primeflow_migration_test database.")

        engine = sa.create_engine(url)
        self.addCleanup(engine.dispose)
        with engine.connect() as connection:
            # Recreate the affected tables as they existed at 0231. The
            # historical migration chain depends on a pre-Alembic schema.
            connection.exec_driver_sql("CREATE TABLE primeflow_report_recipients (email text NOT NULL)")
            for table in (
                "morning_report_settings", "after_break_report_settings", "meetings_report_settings",
                "end_week_bz_report_settings", "today_print_report_settings", "tomorrow_print_report_settings",
            ):
                connection.exec_driver_sql(f"CREATE TABLE {table} (id integer PRIMARY KEY, recipients jsonb)")
            for table in (
                "morning_report_drafts", "after_break_report_drafts", "meetings_report_drafts", "end_week_bz_report_drafts",
            ):
                connection.exec_driver_sql(
                    f"CREATE TABLE {table} (id integer PRIMARY KEY, recipients jsonb, status text NOT NULL)",
                )
            connection.exec_driver_sql(
                "CREATE TABLE reporting_points_settings "
                "(report_type text PRIMARY KEY, recipients jsonb NOT NULL, manual_recipients jsonb NOT NULL)",
            )
            connection.exec_driver_sql(
                "CREATE TABLE weekly_planning_audit_settings "
                "(id integer PRIMARY KEY, recipients_to jsonb, recipients_cc jsonb, recipients_bcc jsonb)",
            )
            connection.execute(sa.text(
                "INSERT INTO reporting_points_settings VALUES ('M2', CAST(:recipients AS jsonb), CAST(:manual AS jsonb))",
            ), {
                "recipients": '{"to":["first@example.com","130primex.eu@gmail.com","last@example.com"]}',
                "manual": '{"cc":["1.3.0primexeu+test@googlemail.com"],"bcc":["keep@example.com"]}',
            })

            scripts = migration_scripts()
            steps = scripts._upgrade_revs("0233_dev_m2_email_reviews", "0231_ga_meeting_attendance")
            self.assertEqual([step.revision.revision for step in steps], [
                "0232_block_130_email_recipient", "0233_dev_m2_email_reviews",
            ])
            operations = Operations(MigrationContext.configure(connection))
            for step in steps:
                migration = step.revision.module
                with patch.object(migration, "op", operations):
                    migration.upgrade()

            actual = connection.exec_driver_sql(
                "SELECT recipients, manual_recipients FROM reporting_points_settings WHERE report_type = 'M2'",
            ).one()
            self.assertEqual(actual, (
                {"to": ["first@example.com", "last@example.com"]},
                {"cc": [], "bcc": ["keep@example.com"]},
            ))
            statuses = connection.exec_driver_sql(
                "INSERT INTO development_m2_email_reviews (message_id) VALUES ('test-email') "
                "RETURNING is_discussed, is_closed",
            ).one()
            self.assertEqual(statuses, (False, False))

    @unittest.skipUnless(os.getenv("MIGRATION_TEST_DATABASE_URL"), "Requires disposable PostgreSQL")
    def test_shared_mailboxes_tables_enforce_send_modes_and_downgrade(self):
        url = sa.make_url(os.environ["MIGRATION_TEST_DATABASE_URL"])
        if url.host not in {"127.0.0.1", "localhost"} or url.database != "primeflow_migration_test":
            self.fail("Use a disposable local primeflow_migration_test database.")
        engine = sa.create_engine(url)
        self.addCleanup(engine.dispose)
        with engine.connect() as connection:
            connection.exec_driver_sql("CREATE TABLE users (id uuid PRIMARY KEY)")
            connection.exec_driver_sql("INSERT INTO users VALUES ('00000000-0000-0000-0000-000000000001')")
            migration = migration_scripts().get_revision("0268_shared_mailboxes").module
            with patch.object(migration, "op", Operations(MigrationContext.configure(connection))):
                migration.upgrade()
                connection.exec_driver_sql("""INSERT INTO shared_mailboxes (id, email, display_name)
                    VALUES ('00000000-0000-0000-0000-0000000000a1', 'nlp@example.com', 'NLP')""")
                connection.exec_driver_sql("""INSERT INTO shared_mailbox_members (mailbox_id, user_id, send_mode)
                    VALUES ('00000000-0000-0000-0000-0000000000a1', '00000000-0000-0000-0000-000000000001', 'approval')""")
                connection.exec_driver_sql("""INSERT INTO shared_mailbox_outgoing (id, mailbox_id, author_id, kind)
                    VALUES (gen_random_uuid(), '00000000-0000-0000-0000-0000000000a1',
                            '00000000-0000-0000-0000-000000000001', 'reply')""")
                self.assertEqual(connection.exec_driver_sql(
                    "SELECT status, to_addresses::text FROM shared_mailbox_outgoing").one(), ("pending", "[]"))
                with connection.begin_nested() as savepoint:
                    with self.assertRaises(sa.exc.IntegrityError):
                        connection.exec_driver_sql("UPDATE shared_mailbox_members SET send_mode = 'always'")
                    savepoint.rollback()
                migration.downgrade()
            remaining = connection.exec_driver_sql(
                "SELECT count(*) FROM pg_tables WHERE tablename IN ('shared_mailboxes', 'shared_mailbox_members', "
                "'shared_mailbox_managers', 'shared_mailbox_outgoing')").scalar()
            self.assertEqual(remaining, 0)
