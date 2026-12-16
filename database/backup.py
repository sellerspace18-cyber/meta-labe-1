"""Local MySQL backup and restore commands for the batch wrappers."""

import argparse
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Sequence

import config

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _client_environment() -> dict[str, str]:
    config.reload_config()
    environment = os.environ.copy()
    if config.MYSQL_PASSWORD:
        environment["MYSQL_PWD"] = config.MYSQL_PASSWORD
    else:
        environment.pop("MYSQL_PWD", None)
    return environment


def _connection_arguments() -> list[str]:
    return [
        f"--host={config.MYSQL_HOST}",
        f"--port={config.MYSQL_PORT}",
        f"--user={config.MYSQL_USER}",
    ]


def _find_client(name: str) -> str:
    executable = shutil.which(name)
    if executable is None:
        raise RuntimeError(f"Could not find {name} on PATH.")
    return executable


def backup_database() -> Path:
    environment = _client_environment()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", config.MYSQL_DATABASE):
        raise RuntimeError("MYSQL_DATABASE must be a simple database identifier.")
    backup_directory = PROJECT_ROOT / "backups"
    backup_directory.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    destination = backup_directory / f"{config.MYSQL_DATABASE}_{timestamp}.sql"
    command = [
        _find_client("mysqldump"),
        *_connection_arguments(),
        "--single-transaction",
        "--routines",
        "--triggers",
        "--events",
        "--databases",
        config.MYSQL_DATABASE,
        f"--result-file={destination}",
    ]
    result = subprocess.run(command, env=environment, check=False)
    if result.returncode:
        destination.unlink(missing_ok=True)
        raise RuntimeError("MySQL backup failed; no backup was retained.")
    return destination


def _select_backup(requested_path: str | None) -> Path:
    if requested_path:
        candidate = Path(requested_path).expanduser().resolve()
    else:
        backup_directory = PROJECT_ROOT / "backups"
        candidates = sorted(
            backup_directory.glob("*.sql"),
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        )
        if not candidates:
            raise RuntimeError("No SQL backup exists under the backups directory.")
        candidate = candidates[0].resolve()
    if candidate.suffix.lower() != ".sql" or not candidate.is_file():
        raise RuntimeError("Restore requires an existing .sql file.")
    return candidate


def restore_database(requested_path: str | None) -> None:
    environment = _client_environment()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", config.MYSQL_DATABASE):
        raise RuntimeError("MYSQL_DATABASE must be a simple database identifier.")
    source = _select_backup(requested_path)
    print("WARNING: restoring a dump can replace current database tables.")
    confirmation = input(
        f"Type the configured database name ({config.MYSQL_DATABASE}) to continue: "
    )
    if confirmation != config.MYSQL_DATABASE:
        raise RuntimeError("Restore cancelled; database name did not match.")
    command = [
        _find_client("mysql"),
        *_connection_arguments(),
    ]
    with source.open("rb") as backup_file:
        result = subprocess.run(
            command,
            stdin=backup_file,
            env=environment,
            check=False,
        )
    if result.returncode:
        raise RuntimeError("MySQL restore failed.")
    print("MySQL restore completed.")


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="action", required=True)
    subparsers.add_parser("backup")
    restore_parser = subparsers.add_parser("restore")
    restore_parser.add_argument("path", nargs="?")
    parsed = parser.parse_args(arguments)
    try:
        if parsed.action == "backup":
            destination = backup_database()
            print(f"MySQL backup created: {destination}")
        else:
            restore_database(parsed.path)
    except (OSError, RuntimeError) as error:
        print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
