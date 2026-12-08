"""Validate the Alembic revisions in the checkout or a Git tree."""

import argparse
from io import BytesIO
from pathlib import Path
import re
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
import warnings

from alembic.config import Config
from alembic.script import ScriptDirectory
from alembic.util import CommandError


BACKEND = Path(__file__).resolve().parents[1]
VERSIONS = Path("backend/alembic/versions")


def validate_migrations(alembic_dir: Path) -> str:
    config = Config()
    config.set_main_option("script_location", str(alembic_dir))
    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)
        scripts = ScriptDirectory.from_config(config)
        heads = scripts.get_heads()
        # Earlier revisions include intentional legacy branches with shared
        # numbers. New, sequential revisions reserve their number once.
        numbers = {}
        for script in scripts.walk_revisions():
            match = re.match(r"^(\d{4})_", script.revision)
            if not match or int(match[1]) < 240:
                continue
            number = match[1]
            if number in numbers:
                raise CommandError(f"Migration number {number} is shared by {numbers[number]} and {script.revision}.")
            numbers[number] = script.revision
    if len(heads) != 1:
        raise CommandError(f"Expected one Alembic head, found: {', '.join(heads) or '(none)'}.")
    return heads[0]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tree", help="Git tree to check instead of the working files")
    args = parser.parse_args()
    try:
        if args.tree:
            archive = subprocess.check_output(
                ["git", "archive", "--format=tar", args.tree, "--", VERSIONS.as_posix()],
                cwd=BACKEND.parent,
            )
            with TemporaryDirectory() as tmp, tarfile.open(fileobj=BytesIO(archive)) as files:
                files.extractall(tmp, filter="data")
                head = validate_migrations(Path(tmp) / VERSIONS.parent)
        else:
            head = validate_migrations(BACKEND / "alembic")
    except (CommandError, UserWarning, KeyError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"Migration conflict check failed: {error}", file=sys.stderr)
        return 1
    print(f"Migration conflict check passed at {head}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
