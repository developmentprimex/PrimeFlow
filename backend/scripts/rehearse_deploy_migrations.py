"""Run pending Alembic migrations on a disposable copy of the production schema."""

from contextlib import contextmanager
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile

from alembic.migration import MigrationContext
from psycopg2.extensions import make_dsn
import sqlalchemy as sa


TOOLS = ("initdb", "pg_ctl", "pg_dump", "pg_restore")


def postgres_tools(major: int) -> dict[str, str]:
    suffix = ".exe" if os.name == "nt" else ""
    configured = os.environ.get("MIGRATION_POSTGRES_BIN")
    candidates = [Path(configured)] if configured else [
        Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "PostgreSQL" / str(major) / "bin",
        Path(f"/usr/lib/postgresql/{major}/bin"),
    ]
    for folder in candidates:
        tools = {name: folder / f"{name}{suffix}" for name in TOOLS}
        if all(path.is_file() for path in tools.values()):
            return {name: str(path.resolve()) for name, path in tools.items()}
    if not configured:
        tools_on_path = {name: shutil.which(name) for name in TOOLS}
        if all(tools_on_path.values()):
            return tools_on_path
    raise RuntimeError(f"PostgreSQL {major} tools are missing. Set MIGRATION_POSTGRES_BIN on the runner.")


def _tail(text, limit=1500):
    if isinstance(text, bytes):
        text = text.decode("utf-8", "replace")
    text = (text or "").strip()
    return text[-limit:]


def _run(stage, args, *, env, timeout, cwd=None, quiet=False, log=None):
    """Quiet tools still report why they failed, so a runner problem can be fixed from the job log.

    Tools that keep a server running (pg_ctl start, with log=) must not get a pipe: the server inherits it
    and the call would wait for it forever. Their failures are read from the log file instead."""
    capture = quiet and log is None
    try:
        subprocess.run(
            args, env=env, cwd=cwd, timeout=timeout, check=True,
            stdout=subprocess.PIPE if capture else subprocess.DEVNULL if quiet else None,
            stderr=subprocess.STDOUT if capture else subprocess.DEVNULL if quiet else None,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    except (OSError, subprocess.SubprocessError) as error:
        output = getattr(error, "output", None)
        details = _tail(output) if output else _tail(str(error)) if isinstance(error, OSError) else ""
        if log is not None and Path(log).is_file():
            details = (details + "\n" + _tail(Path(log).read_text(encoding="utf-8", errors="replace"))).strip()
        if details:
            print(f"{stage} output:\n{details}", file=sys.stderr, flush=True)
        raise RuntimeError(f"{stage} failed ({type(error).__name__}).") from None


def _pg_environment():
    return {key: value for key, value in os.environ.items() if not key.upper().startswith("PG")}


def _allow_postgres_tools(directory, env):
    """Let initdb and postgres read the scratch folder when they drop administrator rights on Windows.

    Python creates temporary folders for the owner only; under an elevated runner that owner is the
    Administrators group, which PostgreSQL's restricted token cannot use. The current user keeps access."""
    if os.name != "nt":
        return
    try:
        row = subprocess.run(["whoami", "/user", "/fo", "csv", "/nh"], capture_output=True, text=True, check=True,
                             timeout=30, creationflags=subprocess.CREATE_NO_WINDOW).stdout.strip()
    except (OSError, subprocess.SubprocessError) as error:
        raise RuntimeError(f"Read the runner user failed ({type(error).__name__}).") from None
    sid = row.rsplit(",", 1)[-1].strip().strip('"')
    if not sid.startswith("S-1-"):
        raise RuntimeError("Read the runner user failed (no SID).")
    _run("Allow PostgreSQL tools to use the scratch folder", [
        "icacls", str(directory), "/grant", f"*{sid}:(OI)(CI)F",
    ], env=env, timeout=30, quiet=True)


@contextmanager
def _scratch_database(tools, directory, env):
    cluster = directory / "cluster"
    password_file = directory / "password"
    password = secrets.token_urlsafe(32)
    password_file.write_text(password + "\n", encoding="ascii")
    try:
        _run("Initialize scratch PostgreSQL", [
            tools["initdb"], "-D", str(cluster), "-U", "postgres", "--auth=scram-sha-256",
            "--pwfile", str(password_file), "--no-locale", "--encoding=UTF8", "--no-instructions",
        ], env=env, timeout=90, quiet=True)
    finally:
        password_file.unlink(missing_ok=True)

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    log = directory / "postgres.log"
    try:
        _run("Start scratch PostgreSQL", [
            tools["pg_ctl"], "-D", str(cluster), "-l", str(log), "-w", "-t", "25", "-o",
            f"-h 127.0.0.1 -p {port} -c unix_socket_directories= -c shared_buffers=32MB -c max_connections=10", "start",
        ], env=env, timeout=35, quiet=True, log=log)
        yield sa.URL.create(
            "postgresql+psycopg2", username="postgres", password=password,
            host="127.0.0.1", port=port, database="postgres",
        )
    finally:
        if (cluster / "postmaster.pid").exists():
            _run("Stop scratch PostgreSQL", [
                tools["pg_ctl"], "-D", str(cluster), "-m", "immediate", "-w", "-t", "20", "stop",
            ], env=env, timeout=25, quiet=True)


def rehearse(connection, source_url, current, head, backend):
    """Return with no server-side writes to the source connection."""
    if current == (head,):
        print(f"Migration rehearsal skipped: database is already at {head}.", flush=True)
        return
    major = connection.dialect.server_version_info[0]
    tools = postgres_tools(major)
    env = _pg_environment()
    if connection.scalar(sa.text("SELECT EXISTS (SELECT 1 FROM pg_foreign_server)")):
        raise RuntimeError("The source contains foreign servers. A schema rehearsal requires an isolated baseline.")

    with tempfile.TemporaryDirectory(prefix="primeflow-migration-") as scratch:
        directory = Path(scratch).resolve()
        _allow_postgres_tools(directory, env)
        archive = directory / "schema.dump"
        snapshot = connection.scalar(sa.text("SELECT pg_export_snapshot()"))
        _, parameters = connection.dialect.create_connect_args(source_url)
        password = parameters.pop("password", None)
        dump_env = {**env, "PGPASSWORD": password} if password is not None else env
        dsn = make_dsn(**{
            **parameters, "connect_timeout": 5, "options": "-c default_transaction_read_only=on",
        })
        _run("Read production schema", [
            tools["pg_dump"], "--dbname", dsn, "--no-password", "--schema-only", "--format=custom",
            "--no-owner", "--no-privileges", "--no-tablespaces", "--no-publications", "--no-subscriptions",
            "--lock-wait-timeout=5s", "--snapshot", snapshot, "--file", str(archive),
        ], env=dump_env, timeout=90)
        # Release the production snapshot before launching or migrating the copy.
        connection.close()

        with _scratch_database(tools, directory, env) as scratch_url:
            scratch_engine = sa.create_engine(scratch_url, poolclass=sa.pool.NullPool)
            try:
                _run("Restore the scratch schema", [
                    tools["pg_restore"], "--dbname", scratch_url.database, "--no-password",
                    "--single-transaction", "--no-owner", "--no-privileges", "--no-tablespaces", str(archive),
                ], env={**env, "PGHOST": scratch_url.host, "PGPORT": str(scratch_url.port),
                        "PGUSER": scratch_url.username, "PGPASSWORD": scratch_url.password}, timeout=120)
                with scratch_engine.begin() as copy:
                    copy.execute(sa.text("INSERT INTO alembic_version (version_num) VALUES (:revision)"), [
                        {"revision": revision} for revision in current
                    ])
                print(f"Rehearsing pending migrations on scratch PostgreSQL: {', '.join(current)} -> {head}.", flush=True)
                _run("Run pending migrations on scratch PostgreSQL", [sys.executable, "-m", "alembic", "upgrade", "head"],
                     cwd=backend, env={**env, "DATABASE_URL": scratch_url.set(
                         drivername="postgresql+asyncpg",
                     ).render_as_string(hide_password=False)}, timeout=240)
                with scratch_engine.connect() as copy:
                    applied = MigrationContext.configure(copy).get_current_heads()
                if applied != (head,):
                    raise RuntimeError(f"Scratch PostgreSQL reached {applied}, expected {head}.")
            finally:
                scratch_engine.dispose()
    print(f"Migration rehearsal passed at {head}.", flush=True)
