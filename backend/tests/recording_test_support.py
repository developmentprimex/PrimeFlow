"""Isolated PostgreSQL fixtures. Never falls back to the application's DB."""
import os
import uuid
from pathlib import Path

import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy.orm import Session

TEST_URL = os.environ.get("RECORDINGS_TEST_DATABASE_URL", "")


def configure_test_environment():
    url = sa.engine.make_url(TEST_URL)
    if url.database != "primeflow_recorder_test" or url.host not in {"127.0.0.1", "localhost"}:
        raise RuntimeError("Recorder tests require the isolated localhost primeflow_recorder_test database")
    async_url = url.set(drivername="postgresql+asyncpg")
    os.environ["DATABASE_URL"] = async_url.render_as_string(hide_password=False)
    os.environ["JWT_SECRET"] = "recorder-tests-only-not-a-production-secret"
    from app.config import settings
    from app.db import engine
    # Pytest may have imported application modules before fixture setup. Both
    # Alembic and the workers must already resolve to the isolated database.
    if sa.engine.make_url(settings.DATABASE_URL) != async_url or engine.url != async_url:
        raise RuntimeError("Set DATABASE_URL from RECORDINGS_TEST_DATABASE_URL before importing the app")
    return url


def prepare_database(*, full_schema=False):
    configure_test_environment()
    # Imports occur only AFTER enforcing and installing the isolated URL.
    from app import models  # noqa: F401
    from app.models.department import Department
    from app.models.user import User
    from app.models.meeting import Meeting, MeetingParticipant
    from app.models.meeting_client import MeetingClient
    from app.models.meeting_note import MeetingNote, MeetingNoteAttachment, MeetingNoteChange, MeetingNotePage
    from app.models.meeting_occurrence_status import MeetingOccurrenceStatus
    from app.models.audit_log import AuditLog
    from app.models.enums import UserRole
    from app.auth.security import create_access_token

    engine = sa.create_engine(TEST_URL)
    with engine.begin() as connection:
        connection.execute(sa.text("DROP SCHEMA public CASCADE"))
        connection.execute(sa.text("CREATE SCHEMA public"))
        if full_schema:
            from app.db import Base
            exclude = {
                "meeting_recordings", "meeting_recording_chunks", "recording_analyses",
                "recording_transcripts", "recording_actions", "recording_protocols",
                "meeting_notes", "meeting_note_attachments", "meeting_note_changes",
                "meeting_session_summaries",
            }
            Base.metadata.create_all(connection, tables=[t for t in Base.metadata.tables.values() if t.name not in exclude and t.schema is None])
        else:
            Department.__table__.create(connection)
            User.__table__.create(connection)
            MeetingClient.__table__.create(connection)
            MeetingNotePage.__table__.create(connection)
            connection.execute(sa.text("CREATE TABLE projects (id UUID PRIMARY KEY, title VARCHAR(200), is_template BOOLEAN NOT NULL DEFAULT false)"))
            Meeting.__table__.create(connection)
            MeetingParticipant.__table__.create(connection)
            MeetingOccurrenceStatus.__table__.create(connection)
            AuditLog.__table__.create(connection)
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    # Model prerequisites are isolated fixtures; execute the actual new migration
    # through Alembic, including downgrade and re-upgrade.
    command.stamp(config, "0152_discord_voice_meetings")
    command.upgrade(config, "0153_meeting_recordings")
    command.downgrade(config, "0152_discord_voice_meetings")
    command.upgrade(config, "0153_meeting_recordings")
    if full_schema:
        command.upgrade(config, '0156_recording_timing')
        command.downgrade(config, '0153_meeting_recordings')
        command.upgrade(config, '0156_recording_timing')
    # Exercise the additive recording-deletion migration independently of the
    # unrelated Mira tables absent from this isolated fixture.
    import importlib.util
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    deletion_path = Path(__file__).resolve().parents[1] / 'alembic/versions/0161_recording_deletion.py'
    spec = importlib.util.spec_from_file_location('recording_deletion_migration', deletion_path)
    deletion = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(deletion)
    with engine.begin() as connection:
        with Operations.context(MigrationContext.configure(connection)):
            deletion.upgrade()
            deletion.downgrade()
            deletion.upgrade()
    if full_schema:
        protocol_path = Path(__file__).resolve().parents[1] / 'alembic/versions/0179_recording_protocols.py'
        spec = importlib.util.spec_from_file_location('recording_protocol_migration', protocol_path)
        protocol = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(protocol)
        with engine.begin() as connection:
            with Operations.context(MigrationContext.configure(connection)):
                protocol.upgrade()
                protocol.downgrade()
                protocol.upgrade()
    project_path = Path(__file__).resolve().parents[1] / 'alembic/versions/0182_recording_project.py'
    spec = importlib.util.spec_from_file_location('recording_project_migration', project_path)
    project_migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(project_migration)
    with engine.begin() as connection:
        with Operations.context(MigrationContext.configure(connection)):
            project_migration.upgrade()
            project_migration.downgrade()
            project_migration.upgrade()
        if full_schema:
            # The recording-analysis migrations above predate meeting notes (0184).
            operations = Operations(MigrationContext.configure(connection))
            operations.add_column("recording_actions", sa.Column("dismissed_at", sa.DateTime(timezone=True), nullable=True))
            MeetingNote.__table__.create(connection)
            MeetingNoteAttachment.__table__.create(connection)
            MeetingNoteChange.__table__.create(connection)
    session_migration = ScriptDirectory.from_config(config).get_revision("0241_meeting_session_summary").module
    with engine.begin() as connection:
        with Operations.context(MigrationContext.configure(connection)):
            session_migration.upgrade()
            session_migration.downgrade()
            session_migration.upgrade()
    with Session(engine) as db:
        department = Department(name="Recorder test", code="REC")
        db.add(department); db.flush()
        people = {}
        for key, role in [("owner", UserRole.STAFF), ("other", UserRole.STAFF), ("participant", UserRole.STAFF), ("manager", UserRole.MANAGER)]:
            person = User(id=uuid.uuid4(), email=f"{key}@example.com", username=key, full_name=key, role=role, password_hash="unused", department_id=department.id, is_active=True)
            db.add(person)
            people[key] = person
        db.flush()
        meeting = Meeting(id=uuid.uuid4(), title="Recorder fixture meeting", department_id=department.id, created_by=people["owner"].id)
        db.add(meeting); db.flush()
        db.add(MeetingParticipant(meeting_id=meeting.id, user_id=people["participant"].id, assignment_source="manual"))
        db.commit()
        fixture = {key: {"id": str(p.id), "token": create_access_token(user_id=p.id, role=p.role.value, department_id=p.department_id)} for key, p in people.items()}
        fixture["meeting_id"] = str(meeting.id)
    engine.dispose()
    return fixture
