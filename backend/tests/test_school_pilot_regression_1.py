# Regression: ISSUE-001 — backup and restore reject an unrelated SQLite file.
# Found by /qa on 2026-12-05.
# Report: .gstack/qa-reports/run-20261205T134835Z/qa-report-single-class-school-pilot-2026-12-05.md
import sqlite3
import subprocess
import sys
from contextlib import closing

import pytest


@pytest.mark.parametrize("command", ("backup", "restore"))
def test_pilot_copy_rejects_an_unrelated_sqlite_database(tmp_path, command, monkeypatch):
    monkeypatch.setenv("PYTHONUTF8", "1")
    source = tmp_path / "source"
    source.mkdir()
    destination = tmp_path / "destination"
    with closing(sqlite3.connect(source / "school.db")) as database, database:
        database.execute("CREATE TABLE notes(text TEXT)")
        database.execute("INSERT INTO notes VALUES ('sample')")

    result = subprocess.run(
        [sys.executable, "-m", "scripts.pilot", command, str(source), str(destination)],
        capture_output=True, encoding="utf-8", timeout=90,
    )

    assert (result.returncode, destination.exists()) == (2, False), result.stdout
    assert "来源必须包含已准备的试用数据库" in result.stderr
