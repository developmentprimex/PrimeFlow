from pathlib import Path
from io import StringIO
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import warnings

from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
import sqlalchemy as sa
from alembic.util import CommandError

from scripts.check_deploy_migrations import planned_head
from scripts.check_revision_conflicts import validate_migrations


def migration_scripts() -> ScriptDirectory:
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    return ScriptDirectory.from_config(config)


class MigrationGraphTests(unittest.TestCase):
    def test_new_migration_numbers_cannot_be_reused_even_with_one_head(self) -> None:
        with TemporaryDirectory() as folder:
            alembic_dir = Path(folder)
            versions = alembic_dir / "versions"
            versions.mkdir()
            (versions / "0240_first.py").write_text(
                'revision = "0240_first"\ndown_revision = None\n', encoding="utf-8",
            )
            self.assertEqual(validate_migrations(alembic_dir), "0240_first")
            (versions / "0240_second.py").write_text(
                'revision = "0240_second"\ndown_revision = "0240_first"\n', encoding="utf-8",
            )
            with self.assertRaisesRegex(CommandError, "Migration number 0240"):
                validate_migrations(alembic_dir)

    def test_deployed_meeting_note_pages_upgrade_to_mailbox_rules(self) -> None:
        scripts = migration_scripts()
        deployed = "0238_meeting_note_pages"
        rules = "0239_mailbox_email_rules"
        self.assertEqual([step.revision.revision for step in scripts._upgrade_revs(rules, deployed)], [rules])

    def test_production_preflight_accepts_known_revisions(self) -> None:
        scripts = migration_scripts()
        head = scripts.get_current_head()
        for current in ((head,), ("0205_px_note_email_source",), ("0206_discord_ga_reaction_files",)):
            with self.subTest(current=current):
                self.assertEqual(planned_head(scripts, current), head)

    def test_reaction_source_columns_are_added_after_both_versions_of_0206(self) -> None:
        scripts = migration_scripts()
        restore = "0206_discord_ga_reaction_files"
        repair = "0212_ga_reaction_source"
        steps = scripts._upgrade_revs("head", restore)
        self.assertIn(repair, [step.revision.revision for step in steps])
        self.assertNotIn(restore, [step.revision.revision for step in steps])

        output = StringIO()
        operations = Operations(MigrationContext.configure(
            dialect_name="postgresql", opts={"as_sql": True, "output_buffer": output},
        ))
        migration = scripts.get_revision(repair).module
        with patch.object(migration, "op", operations):
            migration.upgrade()
        sql = output.getvalue()
        self.assertIn("ADD COLUMN IF NOT EXISTS message_channel_id VARCHAR(32)", sql)
        self.assertIn("ADD COLUMN IF NOT EXISTS message_author_id VARCHAR(32)", sql)
        self.assertNotIn("attachment_count", sql)

    def test_production_preflight_rejects_unknown_or_missing_revision(self) -> None:
        scripts = migration_scripts()
        with self.assertRaisesRegex(CommandError, "not_in_the_deployment"):
            planned_head(scripts, ("not_in_the_deployment",))
        with self.assertRaisesRegex(CommandError, "has no Alembic revision"):
            planned_head(scripts, ())

    def test_deployed_pause_and_symbol_comment_merge_is_recognized(self) -> None:
        scripts = migration_scripts()
        deployed = "0204_merge_pause_symbol_heads"
        pause = "0203_allow_paused_note_tasks"
        comments = "0203_task_symbol_comment_events"
        self.assertEqual(set(scripts.get_revision(deployed).down_revision), {pause, comments})
        self.assertEqual(scripts._upgrade_revs(deployed, deployed), [])
        for current, expected in ((pause, [comments, deployed]), (comments, [pause, deployed])):
            with self.subTest(current=current):
                steps = scripts._upgrade_revs(deployed, current)
                self.assertEqual([step.revision.revision for step in steps], expected)

    def test_paused_note_tasks_migration_handles_both_existing_constraint_names(self) -> None:
        scripts = migration_scripts()
        migration = scripts.get_revision("0203_allow_paused_note_tasks").module
        metadata = sa.MetaData(naming_convention={"ck": "ck_%(table_name)s_%(constraint_name)s"})

        for direction in ("upgrade", "downgrade"):
            with self.subTest(direction=direction):
                output = StringIO()
                operations = Operations(MigrationContext.configure(
                    dialect_name="postgresql",
                    opts={"as_sql": True, "output_buffer": output, "target_metadata": metadata},
                ))
                with patch.object(migration, "op", operations):
                    getattr(migration, direction)()
                sql = output.getvalue()
                self.assertIn("DROP CONSTRAINT IF EXISTS ck_tasks_ga_note_status_valid", sql)
                self.assertIn("DROP CONSTRAINT IF EXISTS ck_tasks_ck_tasks_ga_note_status_valid", sql)
                self.assertIn("ADD CONSTRAINT ck_tasks_ga_note_status_valid CHECK", sql)
                self.assertNotIn("ADD CONSTRAINT ck_tasks_ck_tasks_ga_note_status_valid", sql)
                self.assertIn("'WAITING_CLIENT', 'WAITING_CONFIRMATION'", sql)
                self.assertEqual("'DONE', 'PAUSED')" in sql, direction == "upgrade")

    def test_task_plan_feedback_recognizes_the_deployed_revision(self) -> None:
        scripts = migration_scripts()
        deployed = "0196_task_plan_feedback"
        parent = "0195_ga_discord_mentions"
        self.assertEqual(scripts.get_revision(deployed).down_revision, parent)
        self.assertEqual(scripts._upgrade_revs(deployed, deployed), [])
        self.assertEqual([step.revision.revision for step in scripts._upgrade_revs(deployed, parent)], [deployed])

        output = StringIO()
        operations = Operations(MigrationContext.configure(
            dialect_name="postgresql", opts={"as_sql": True, "output_buffer": output},
        ))
        migration = scripts.get_revision(deployed).module
        with patch.object(migration, "op", operations):
            migration.upgrade()
        sql = output.getvalue()
        self.assertIn("CREATE TABLE task_plan_feedback", sql)
        self.assertIn("continuation VARCHAR(2)", sql)
        self.assertIn("updated_at TIMESTAMP WITH TIME ZONE NOT NULL", sql)
        self.assertIn("PRIMARY KEY (target_date, task_id, user_id)", sql)
        self.assertIn("FOREIGN KEY(task_id) REFERENCES tasks (id) ON DELETE CASCADE", sql)
        self.assertIn("FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE", sql)

    def test_discord_recorders_and_ga_personal_upgrade_from_either_deployed_branch(self) -> None:
        scripts = migration_scripts()
        merge = "0175_merge_discord_ga_personal"
        recorders = "0174_discord_separate_recorders"
        personal = "0174_ga_personal_discord"
        for deployed, expected in (
            (recorders, {personal, merge}),
            (personal, {recorders, merge}),
            ((recorders, personal), {merge}),
            ("0173_merge_mira_ga_personal", {recorders, personal, merge}),
        ):
            with self.subTest(deployed=deployed):
                revisions = [step.revision.revision for step in scripts._upgrade_revs(merge, deployed)]
                self.assertEqual(set(revisions), expected)
                self.assertEqual(revisions[-1], merge)
        self.assertEqual(scripts._upgrade_revs(merge, merge), [])

    def test_tablet_devices_follow_the_merged_discord_and_personal_head(self) -> None:
        scripts = migration_scripts()
        devices = "0176_ga_personal_devices"
        merge = "0175_merge_discord_ga_personal"
        self.assertEqual(len(scripts.get_heads()), 1)
        self.assertEqual(scripts.get_revision(devices).down_revision, merge)
        for deployed in (merge, "0174_discord_separate_recorders", "0174_ga_personal_discord"):
            revisions = [step.revision.revision for step in scripts._upgrade_revs(devices, deployed)]
            self.assertEqual(revisions[-1], devices)
            self.assertEqual(revisions.count(devices), 1)

    def test_task_repetitive_flag_follows_tablet_devices_on_the_single_head(self) -> None:
        scripts = migration_scripts()
        repetitive = "0177_task_is_repetitive"
        devices = "0176_ga_personal_devices"
        self.assertEqual(scripts.get_revision(repetitive).down_revision, devices)
        self.assertEqual(len(scripts.get_heads()), 1)
        revisions = [step.revision.revision for step in scripts._upgrade_revs("head", devices)]
        self.assertEqual(revisions[0], repetitive)
        self.assertEqual(revisions.count(repetitive), 1)
        self.assertEqual(revisions[-1], scripts.get_current_head())

    def test_mira_notes_and_ga_personal_upgrade_from_either_deployed_branch(self) -> None:
        scripts = migration_scripts()
        head = "0173_merge_mira_ga_personal"
        notes = "0171_mira_notes_px_visibility"
        personal = "0172_ga_personal_department"
        self.assertEqual(set(scripts.get_revision(head).down_revision), {notes, personal})
        for deployed, required, already_applied in (
            (notes, {"0171_ga_personal", personal}, {notes}),
            (personal, {notes}, {"0171_ga_personal", personal}),
            ((notes, personal), set(), {notes, "0171_ga_personal", personal}),
            ("0170_discord_one_h_reports", {notes, "0171_ga_personal", personal}, set()),
        ):
            with self.subTest(deployed=deployed):
                revisions = [step.revision.revision for step in scripts._upgrade_revs(head, deployed)]
                self.assertTrue(required.issubset(revisions))
                self.assertTrue(already_applied.isdisjoint(revisions))
                self.assertEqual(revisions[-1], head)
        self.assertEqual(scripts._upgrade_revs(head, head), [])

    def test_mira_desktop_deployed_stamp_upgrades_without_recreating_its_tables(self) -> None:
        scripts = migration_scripts()
        desktop = scripts.get_revision("0165_mira_desktop")
        repetitive = scripts.get_revision("0165_system_task_is_repetitive")
        merge = scripts.get_revision("0166_merge_mira_repetitive")
        self.assertEqual(desktop.down_revision, "0164_project_is_active")
        self.assertEqual(set(merge.down_revision), {desktop.revision, repetitive.revision})
        for deployed, required, already_applied in (
            (desktop.revision, repetitive.revision, {desktop.revision}),
            (repetitive.revision, desktop.revision, {repetitive.revision}),
            ((desktop.revision, repetitive.revision), merge.revision, {desktop.revision, repetitive.revision}),
            ("0164_project_is_active", desktop.revision, set()),
        ):
            with self.subTest(deployed=deployed):
                revisions = [step.revision.revision for step in scripts._upgrade_revs(merge.revision, deployed)]
                self.assertIn(required, revisions)
                self.assertTrue(already_applied.isdisjoint(revisions))
                self.assertEqual(revisions[-1], merge.revision)
        self.assertEqual(scripts._upgrade_revs(merge.revision, merge.revision), [])

    def test_restored_mira_desktop_migration_creates_capture_tables(self) -> None:
        migration = migration_scripts().get_revision("0165_mira_desktop").module
        output = StringIO()
        operations = Operations(MigrationContext.configure(
            dialect_name="postgresql", opts={"as_sql": True, "output_buffer": output},
        ))
        with patch.object(migration, "op", operations):
            migration.upgrade()
        sql = output.getvalue()
        self.assertIn("CREATE TABLE mira_desktop_sessions", sql)
        self.assertIn("CREATE TABLE mira_desktop_segments", sql)
        self.assertIn("CONSTRAINT uq_mira_desktop_segment_sequence UNIQUE (session_id, sequence)", sql)
        self.assertIn("FOREIGN KEY(session_id) REFERENCES mira_desktop_sessions (id) ON DELETE CASCADE", sql)
        self.assertIn("CREATE INDEX ix_mira_desktop_sessions_user_id", sql)
        self.assertIn("CREATE INDEX ix_mira_desktop_segments_session_id", sql)

    def test_recording_deletion_recognizes_the_deployed_stamp_without_reapplying_it(self) -> None:
        scripts = migration_scripts()
        revision = scripts.get_revision("0161_recording_deletion")
        self.assertEqual(revision.down_revision, "0160_mira_host_px_notes")
        self.assertEqual(scripts._upgrade_revs(revision.revision, revision.revision), [])
        self.assertNotIn(revision.revision, [
            step.revision.revision for step in scripts._upgrade_revs("heads", revision.revision)
        ])
        self.assertEqual(
            [step.revision.revision for step in scripts._upgrade_revs(revision.revision, revision.down_revision)],
            [revision.revision],
        )

    def test_recording_deletion_upgrade_and_downgrade_preserve_existing_recordings(self) -> None:
        migration = migration_scripts().get_revision("0161_recording_deletion").module
        engine = sa.create_engine("sqlite://")
        try:
            with engine.begin() as connection:
                connection.execute(sa.text("CREATE TABLE meeting_recordings (id TEXT PRIMARY KEY, title TEXT NOT NULL)"))
                connection.execute(sa.text("INSERT INTO meeting_recordings VALUES ('existing', 'Keep this recording')"))
                operations = Operations(MigrationContext.configure(connection))
                with patch.object(migration, "op", operations):
                    migration.upgrade()
                    columns = {column["name"]: column for column in sa.inspect(connection).get_columns("meeting_recordings")}
                    self.assertTrue(columns["deleted_at"]["nullable"])
                    self.assertTrue(columns["files_purged_at"]["nullable"])
                    indexes = sa.inspect(connection).get_indexes("meeting_recordings")
                    self.assertEqual([(index["name"], index["column_names"], index["unique"]) for index in indexes],
                                     [("ix_deleted_at", ["deleted_at"], 0)])
                    self.assertEqual(connection.execute(sa.text("SELECT id, title, deleted_at, files_purged_at FROM meeting_recordings")).one(),
                                     ("existing", "Keep this recording", None, None))
                    migration.downgrade()
                self.assertEqual(connection.execute(sa.text("SELECT id, title FROM meeting_recordings")).one(),
                                 ("existing", "Keep this recording"))
                self.assertNotIn("deleted_at", {column["name"] for column in sa.inspect(connection).get_columns("meeting_recordings")})
        finally:
            engine.dispose()

    def test_recording_deletion_migration_emits_the_observed_postgresql_schema(self) -> None:
        migration = migration_scripts().get_revision("0161_recording_deletion").module
        output = StringIO()
        operations = Operations(MigrationContext.configure(
            dialect_name="postgresql", opts={"as_sql": True, "output_buffer": output},
        ))
        with patch.object(migration, "op", operations):
            migration.upgrade()
        sql = output.getvalue()
        self.assertIn("ADD COLUMN deleted_at TIMESTAMP WITH TIME ZONE", sql)
        self.assertIn("ADD COLUMN files_purged_at TIMESTAMP WITH TIME ZONE", sql)
        self.assertNotIn("deleted_at TIMESTAMP WITH TIME ZONE NOT NULL", sql)
        self.assertIn("CREATE INDEX ix_deleted_at ON meeting_recordings (deleted_at)", sql)

    def test_revisions_are_unique_and_have_one_head(self) -> None:
        # Alembic only warns about duplicate IDs, so a zero exit code alone
        # does not establish that the migration graph is valid.
        with warnings.catch_warnings():
            warnings.simplefilter("error", UserWarning)
            scripts = migration_scripts()
            heads = scripts.get_heads()
            self.assertEqual(len(heads), 1, f"Expected one Alembic head, found: {', '.join(heads) or '(none)'}")
            revisions = list(scripts.walk_revisions())
        self.assertEqual(len({item.revision for item in revisions}), len(revisions))

    def test_deployed_marker_remains_an_ancestor_of_person_comments(self) -> None:
        scripts = migration_scripts()
        marker = scripts.get_revision("0135_realization_daily_comments")
        successor = scripts.get_revision("0136_person_comments")
        self.assertEqual(Path(marker.path).name, "0135_realization_daily_comments.py")
        self.assertEqual(successor.down_revision, marker.revision)
        path = list(scripts.iterate_revisions("heads", marker.revision))
        self.assertIn(successor.revision, [item.revision for item in path])

    def test_upgrade_accepts_both_deployed_person_comment_ids(self) -> None:
        scripts = migration_scripts()
        for deployed in (
            "0136_person_comments",
            "0136_daily_person_comments",
            "0140_report_manual_questions",
        ):
            with self.subTest(deployed=deployed):
                # Exercise Alembic's upgrade planner with the actual deployed
                # stamps, without connecting to or modifying a server database.
                steps = scripts._upgrade_revs("heads", deployed)
                revisions = [step.revision.revision for step in steps]
                self.assertEqual(revisions[-1], scripts.get_current_head())
                self.assertIn("0141_merge_person_comment_ids", revisions)
                self.assertNotIn("0136_person_comments", revisions)
                self.assertNotIn("20260811_add_realization_review_answers", revisions)

    def test_alternate_marker_has_no_schema_operations(self) -> None:
        scripts = migration_scripts()
        marker = scripts.get_revision("0136_daily_person_comments")
        self.assertEqual(marker.down_revision, "0136_person_comments")
        with patch.object(scripts.get_revision("0136_person_comments").module, "op") as operations:
            marker.module.upgrade()
            marker.module.downgrade()
        self.assertEqual(operations.mock_calls, [])

    def test_missing_table_emits_postgresql_schema_with_unique_person_comments(self) -> None:
        migration = migration_scripts().get_revision("0136_person_comments").module
        output = StringIO()
        operations = Operations(MigrationContext.configure(
            dialect_name="postgresql", opts={"as_sql": True, "output_buffer": output},
        ))
        with patch.object(migration, "op", operations), patch.object(migration.sa, "inspect") as inspect:
            inspect.return_value.has_table.return_value = False
            migration.upgrade()
        sql = output.getvalue()
        self.assertIn("CREATE TABLE realization_daily_person_comments", sql)
        self.assertIn("UNIQUE (period_id, user_id)", sql)
        self.assertIn("FOREIGN KEY(period_id) REFERENCES realization_periods (id) ON DELETE CASCADE", sql)
        self.assertIn("CREATE INDEX ix_realization_daily_person_comments_period_id", sql)
        self.assertIn("CREATE INDEX ix_realization_daily_person_comments_user_id", sql)

    def test_person_comment_upgrade_preserves_rows_and_repairs_missing_index(self) -> None:
        migration = migration_scripts().get_revision("0136_person_comments").module
        # An isolated in-memory database exercises the actual DDL and row
        # preservation without connecting to the configured server database.
        engine = sa.create_engine("sqlite://")
        try:
            with engine.begin() as connection:
                operations = Operations(MigrationContext.configure(connection))
                # Seed the schema that an earlier deployment of the colliding
                # revision would have left behind. TEXT IDs avoid relying on
                # PostgreSQL's gen_random_uuid() inside this SQLite fixture.
                connection.execute(sa.text(
                    "CREATE TABLE realization_daily_person_comments ("
                    "id TEXT PRIMARY KEY, period_id TEXT NOT NULL, user_id TEXT NOT NULL, "
                    "comment TEXT, updated_by TEXT, "
                    "created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP NOT NULL, "
                    "updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP NOT NULL, "
                    "CONSTRAINT uq_realization_daily_person_comment UNIQUE (period_id, user_id))"
                ))
                with patch.object(migration, "op", operations):
                    connection.execute(sa.text(
                        "INSERT INTO realization_daily_person_comments (id, period_id, user_id, comment) "
                        "VALUES ('row-id', 'period-id', 'user-id', 'Existing comment')"
                    ))
                    # The colliding 0135 may have already created this table.
                    migration.upgrade()
                    connection.execute(sa.text("DROP INDEX ix_realization_daily_person_comments_user_id"))
                    migration.upgrade()
                self.assertEqual(
                    connection.execute(sa.text("SELECT comment FROM realization_daily_person_comments")).scalars().all(),
                    ["Existing comment"],
                )
                indexes = {item["name"] for item in sa.inspect(connection).get_indexes("realization_daily_person_comments")}
                self.assertTrue({
                    "ix_realization_daily_person_comments_period_id",
                    "ix_realization_daily_person_comments_user_id",
                }.issubset(indexes))
        finally:
            engine.dispose()


if __name__ == "__main__":
    unittest.main()
