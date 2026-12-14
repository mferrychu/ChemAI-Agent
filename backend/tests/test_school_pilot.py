import json
import sqlite3
import subprocess
import sys
from contextlib import closing

from fastapi.testclient import TestClient

from backend.tests.conftest import create_demo_app as create_app
from backend.tests.test_exams import add, create_paper, data, publish
from scripts.pilot import create_pilot_app


def test_pilot_accounts_exams_and_restoration(tmp_path, database, monkeypatch):
    monkeypatch.setenv("CHEMAI_FAKE_MODEL", "1")
    monkeypatch.setenv("PYTHONUTF8", "1")
    pilot = tmp_path / "pilot"
    backup = tmp_path / "backup"
    restored = tmp_path / "restored"
    frontend = tmp_path / "dist"
    (frontend / "assets").mkdir(parents=True)
    (frontend / "index.html").write_text("<h1>pilot frontend</h1>", encoding="utf-8")
    (frontend / "assets" / "app.js").write_text("export {};", encoding="utf-8")
    roster = tmp_path / "roster.json"
    teacher = {"username": "teacher-pilot", "name": "Teacher", "password": "fictional-teacher-password"}
    student = {"username": "student-pilot", "name": "Student", "password": "fictional-student-password"}
    roster.write_text(json.dumps({"class_name": "Pilot class", "teacher": teacher, "students": [student]}),
                      encoding="utf-8")

    def command(*args, expected=0):
        run = subprocess.run([sys.executable, "-m", "scripts.pilot", *map(str, args)],
                             capture_output=True, encoding="utf-8")
        assert run.returncode == expected, run.stderr
        assert teacher["password"] not in run.stdout + run.stderr
        assert student["password"] not in run.stdout + run.stderr

    command("prepare", pilot, roster)
    payload = json.loads(roster.read_text(encoding="utf-8"))
    payload["students"][0]["password"] = "fictional-replacement-password"
    roster.write_text(json.dumps(payload), encoding="utf-8")
    command("prepare", pilot, roster)
    altered = {**payload, "students": [{**student, "username": "other"}]}
    roster.write_text(json.dumps(altered), encoding="utf-8")
    command("prepare", pilot, roster, expected=2)
    payload["students"].append(teacher)
    roster.write_text(json.dumps(payload), encoding="utf-8")
    command("prepare", pilot, roster, expected=2)

    def login(client, user):
        credentials = {key: user[key] for key in ("username", "password")}
        return {"Authorization": "Bearer " + data(client.post("/api/auth/login", json=credentials))["access_token"]}

    with TestClient(create_pilot_app(pilot, frontend)) as client:
        assert "pilot frontend" in client.get("/student/exams").text
        assert client.get("/assets/app.js").text == "export {};"
        assert client.get("/api/health").json()["success"]
        assert client.get("/api/unknown").status_code == 404
        assert client.post("/api/auth/login", json={"username": "teacher01", "password": "chemai123"}).status_code == 401
        teacher_headers = login(client, teacher)
        student_headers = login(client, student)
        [classroom] = data(client.get("/api/classes", headers=teacher_headers))
        question = data(client.post("/api/questions", headers=teacher_headers, json={
            "stem": "Pilot question", "type": "single", "options": ["yes", "no"],
            "answer": "A", "explanation": "", "difficulty": 1,
        }), 201)["id"]
        data(client.patch(f"/api/questions/{question}/status", headers=teacher_headers, json={"status": "approved"}))
        paper = create_paper(client, teacher_headers)
        data(add(client, teacher_headers, paper, question))
        assert data(publish(client, teacher_headers, paper, classroom["id"]))["recipient_count"] == 1
        [attempt] = data(client.get("/api/student/exams", headers=student_headers))["items"]
        url = f"/api/student/exams/{attempt['id']}"
        data(client.post(url + "/start", headers=student_headers))
        result = data(client.post(url + "/submit", headers=student_headers, json={"answers": {str(question): "A"}}))
        assert result["score"] == 100.0
        chat = client.post("/api/chat", headers=student_headers, json={"message": "你好"})
        assert chat.headers["content-type"].startswith("text/event-stream")
        assert "event: done" in chat.text

    original = (pilot / "school.db").read_bytes()
    command("backup", pilot, backup)
    command("restore", backup, restored)
    command("restore", backup, pilot, expected=2)
    assert (pilot / "school.db").read_bytes() == original
    with TestClient(create_pilot_app(restored, frontend)) as client:
        headers = login(client, student)
        saved = data(client.get(url + "/result", headers=headers))
        assert saved["score"] == 100.0
        assert saved["questions"][0]["student_answer"] == "A"
        assert data(client.get("/api/chat/history", headers=headers))["turns"]

    demo_users = ("admin01", "teacher01", "student01", "student02")

    def demo_login(client, name):
        return client.post("/api/auth/login", json={"username": name, "password": "chemai123"})

    with TestClient(create_app(restored / "school.db")) as legacy:
        with closing(sqlite3.connect(restored / "school.db")) as connection, connection:
            connection.execute("UPDATE users SET username = 'admin01' WHERE username = 'admin'")
        sessions = [data(demo_login(legacy, name)) for name in demo_users]
    for _ in range(2):
        with TestClient(create_pilot_app(restored, frontend)) as restarted:
            for name, session in zip(demo_users, sessions):
                assert demo_login(restarted, name).status_code == 401
                assert restarted.post("/api/auth/refresh", json={"refresh_token": session["refresh_token"]}).status_code == 401
                headers = {"Authorization": "Bearer " + session["access_token"]}
                assert restarted.get("/api/chat/history", headers=headers).status_code == 401
            login(restarted, student)
