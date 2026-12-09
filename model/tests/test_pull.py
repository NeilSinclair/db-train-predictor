"""Tests for pulling the extracts over SSH. No real SSH is run."""

import subprocess

import pytest

from db_model import pull


def test_ssh_command_reads_the_backup_copy_read_only():
    command = pull.ssh_command("user@host", "stops")
    assert command[:2] == ["ssh", "user@host"]
    assert command[2] == ("docker run --rm -i --user 10001:10001 -v /var/lib/db-ml-backup:/b:ro "
                          "--entrypoint python db-ml - /b/db_ml.sqlite stops")


def test_ssh_command_refuses_unknown_tables():
    with pytest.raises(ValueError):
        pull.ssh_command("user@host", "stops; rm -rf /")


def test_pull_table_saves_the_stream(tmp_path, monkeypatch):
    calls = []

    def fake_run(command, stdin, stdout, check):
        """Stands in for SSH: records the call and writes some bytes."""
        calls.append((command, stdin.read()))
        stdout.write(b"gzip bytes")

    monkeypatch.setattr(subprocess, "run", fake_run)
    path = pull.pull_table("user@host", "stations", tmp_path)
    assert path == tmp_path / "stations.csv.gz"
    assert path.read_bytes() == b"gzip bytes"
    command, script = calls[0]
    assert command == pull.ssh_command("user@host", "stations")
    assert script == pull.EXTRACT_SCRIPT.read_bytes()


def test_a_failed_pull_keeps_the_earlier_file(tmp_path, monkeypatch):
    (tmp_path / "stops.csv.gz").write_bytes(b"yesterday")

    def failing_run(command, stdin, stdout, check):
        """Writes half a stream, then fails like a dropped connection."""
        stdout.write(b"half")
        raise subprocess.CalledProcessError(255, command)

    monkeypatch.setattr(subprocess, "run", failing_run)
    with pytest.raises(subprocess.CalledProcessError):
        pull.pull_table("user@host", "stops", tmp_path)
    assert (tmp_path / "stops.csv.gz").read_bytes() == b"yesterday"
    assert list(tmp_path.iterdir()) == [tmp_path / "stops.csv.gz"]
