# Regression: ISSUE-002 — accept UTF-8 rosters with a Windows BOM.
# Found by /qa on 2026-12-05.
# Report: .gstack/qa-reports/run-20261205T134835Z/qa-report-single-class-school-pilot-2026-12-05.md
import json
import subprocess
import sys

from fastapi.testclient import TestClient

from backend.app.main import create_app


def test_prepare_accepts_a_roster_saved_as_utf8_with_bom(tmp_path, database, monkeypatch):
    monkeypatch.setenv("PYTHONUTF8", "1")
    roster = tmp_path / "roster.json"
    teacher = {"username": "pilot-qa-teacher", "name": "演练教师", "password": "fictional-pilot-teacher"}
    student = {"username": "pilot-qa-student", "name": "演练学生", "password": "fictional-pilot-student"}
    roster.write_text(json.dumps({"class_name": "演练班", "teacher": teacher, "students": [student]},
                                 ensure_ascii=False), encoding="utf-8-sig")
    pilot = tmp_path / "pilot"

    result = subprocess.run(
        [sys.executable, "-m", "scripts.pilot", "prepare", str(pilot), str(roster)],
        capture_output=True, encoding="utf-8", timeout=120,
    )

    assert result.returncode == 0, result.stderr
    with TestClient(create_app(pilot / "school.db", pilot=True)) as client:
        response = client.post("/api/auth/login", json={
            "username": student["username"], "password": student["password"],
        })
        assert response.status_code == 200
        assert response.json()["data"]["user"]["name"] == student["name"]
