"""Pulls the training extracts from the VPS's nightly backup copy (D28).

Pipes ``extract.py`` over SSH into a throwaway collector container that
reads the backup copy read-only, and saves each table as
``data/model/<table>.csv.gz``. The SSH destination comes from ``--host``
or the ``DB_ML_SSH_HOST`` environment variable (e.g. ``user@host``)::

    $ uv run db-model-pull --host user@host

A file is only replaced once its table has arrived in full.
"""

import argparse
import os
import shlex
import subprocess
from pathlib import Path

from db_model import DATA_DIR
from db_model.extract import QUERIES

EXTRACT_SCRIPT = Path(__file__).with_name("extract.py")
BACKUP_DIR = "/var/lib/db-ml-backup"
BACKUP_FILE = "db_ml.sqlite"
# The collector image and the UID that can read the backup copy (D16, D24).
IMAGE = "db-ml"
USER = "10001:10001"


def ssh_command(host: str, table: str) -> list[str]:
    """Builds the command that streams one table from the VPS.

    Args:
        host: The SSH destination, e.g. ``user@host``.
        table: One of the tables in ``extract.QUERIES``.

    Returns:
        The command, to run with ``extract.py`` on stdin.

    Raises:
        ValueError: If the table is unknown.
    """
    if table not in QUERIES:
        raise ValueError(f"Unknown table: {table}")
    remote = [
        "docker", "run", "--rm", "-i", "--user", USER,
        "-v", f"{BACKUP_DIR}:/b:ro", "--entrypoint", "python", IMAGE,
        "-", f"/b/{BACKUP_FILE}", table,
    ]
    return ["ssh", host, shlex.join(remote)]


def pull_table(host: str, table: str, data_dir: Path = DATA_DIR) -> Path:
    """Streams one table from the VPS into ``data_dir``.

    Args:
        host: The SSH destination.
        table: The table to pull.
        data_dir: Where to save it.

    Returns:
        The path of the saved file.

    Raises:
        subprocess.CalledProcessError: If SSH or the extract fails. Any
            earlier copy of the file is left in place.
    """
    data_dir.mkdir(parents=True, exist_ok=True)
    target = data_dir / f"{table}.csv.gz"
    partial = target.with_suffix(".gz.part")
    try:
        with EXTRACT_SCRIPT.open("rb") as script, partial.open("wb") as out:
            subprocess.run(ssh_command(host, table), stdin=script, stdout=out, check=True)
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)
    return target


def main() -> None:
    """Pulls every table, printing each file's size."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default=os.environ.get("DB_ML_SSH_HOST"),
                        help="SSH destination (default: $DB_ML_SSH_HOST)")
    args = parser.parse_args()
    if not args.host:
        parser.error("give --host or set DB_ML_SSH_HOST")
    for table in QUERIES:
        path = pull_table(args.host, table)
        print(f"{table}: {path.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
