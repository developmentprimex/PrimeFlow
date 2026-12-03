"""Read the production revision and validate the deployment's upgrade path."""

import argparse
import json
import os
from pathlib import Path
import sys
import warnings

from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from alembic.util import CommandError
from dotenv import dotenv_values
import sqlalchemy as sa


def planned_head(scripts: ScriptDirectory, current: tuple[str, ...]) -> str:
    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)
        head = scripts.get_current_head()
        if head is None:
            raise CommandError("The deployment commit has no Alembic head.")
        if not current:
            raise CommandError("The production database has no Alembic revision.")
        for revision in current:
            if scripts.get_revision(revision).revision != revision:
                raise CommandError(f"The deployment commit does not contain the exact revision {revision}.")
        scripts._upgrade_revs(head, current)
    return head


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rehearse", action="store_true", help="Run pending migrations on a scratch schema.")
    parser.add_argument("--expect-rehearsal", action="store_true", help="Verify the production revisions rehearsed by the plan.")
    args = parser.parse_args()
    backend = Path(__file__).resolve().parents[1]
    database_url = os.environ.get("DATABASE_URL") or dotenv_values(backend / ".env").get("DATABASE_URL")
    if not database_url:
        print("Migration preflight failed: DATABASE_URL is missing.", file=sys.stderr)
        return 1

    current: tuple[str, ...] = ()
    try:
        config = Config()
        config.set_main_option("script_location", str(backend / "alembic"))
        scripts = ScriptDirectory.from_config(config)
        url = sa.make_url(database_url).set(drivername="postgresql+psycopg2")
        engine = sa.create_engine(url, connect_args={
            "connect_timeout": 5,
            "options": "-c default_transaction_read_only=on -c statement_timeout=5000",
        }, isolation_level="REPEATABLE READ", poolclass=sa.pool.NullPool)
        try:
            with engine.connect() as connection:
                current = tuple(sorted(MigrationContext.configure(connection).get_current_heads()))
                head = planned_head(scripts, current)
                migration_base = json.dumps(current, separators=(",", ":"))
                if args.expect_rehearsal and migration_base != os.environ.get("EXPECTED_MIGRATION_BASE"):
                    raise CommandError("Production database revisions differ from the rehearsal. Run a new deployment plan.")
                if args.rehearse:
                    from scripts.rehearse_deploy_migrations import rehearse

                    rehearse(connection, url, current, head, backend)
                    if output := os.environ.get("GITHUB_OUTPUT"):
                        with open(output, "a", encoding="utf-8") as stream:
                            stream.write(f"migration_base={migration_base}\n")
        finally:
            engine.dispose()
    except (CommandError, UserWarning, KeyError, RuntimeError) as error:
        revisions = ", ".join(current) or "(none)"
        print(f"Migration preflight failed (production revisions: {revisions}): {error}", file=sys.stderr)
        return 1
    except sa.exc.SQLAlchemyError as error:
        print(f"Migration preflight could not read the production database ({type(error).__name__}).", file=sys.stderr)
        return 1

    print(f"Migration preflight passed: {', '.join(current)} -> {head}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
