from fastapi.testclient import TestClient
from pwdlib import PasswordHash
from sqlalchemy import insert

from backend.tests.conftest import create_demo_app as create_app
from backend.app.storage import database_engine, users
from backend.tests.conftest import auth
from backend.tests.test_exams import data, prepare, school


def test_edit_review_and_delete(database):
    with TestClient(create_app(database)) as client:
        teacher = auth(client)
        student = auth(client, "student01")
        admin = auth(client, "admin")
        payload = {"stem": "新题", "type": "fill", "answer": "NaCl", "difficulty": 1}
        draft = client.post("/api/questions", json=payload, headers=teacher).json()["data"]
        url = f"/api/questions/{draft['id']}"
        for headers in (student, admin):
            assert client.put(url, json=payload, headers=headers).status_code == 403
            assert client.patch(url + "/status", json={"status": "approved"}, headers=headers).status_code == 403
            assert client.delete(url, headers=headers).status_code == 403
        assert client.put(url, json=payload | {"stem": "修改后"}, headers=teacher).json()["data"]["stem"] == "修改后"
        assert client.patch(url + "/status", json={"status": "pending"}, headers=teacher).status_code == 200
        assert client.put(url, json=payload, headers=teacher).status_code == 200
        assert client.patch(url + "/status", json={"status": "approved"}, headers=teacher).status_code == 200
        assert client.put(url, json=payload, headers=teacher).status_code == 400
        assert client.patch(url + "/status", json={"status": "pending"}, headers=teacher).status_code == 400
        assert client.delete(url, headers=teacher).status_code == 200
        assert client.patch("/api/questions/2/status", json={"status": "approved"}, headers=teacher).status_code == 200


def test_filters_scope_visibility_and_second_page(database):
    with TestClient(create_app(database)) as client:
        with database_engine(database).begin() as connection:
            connection.execute(insert(users).values(username="teacher02", name="老师二", role="teacher",
                password_hash=PasswordHash.recommended().hash("chemai123")))
        teacher, colleague, student = (auth(client, name) for name in ("teacher01", "teacher02", "student01"))
        payload = {"stem": "筛选题", "type": "fill", "answer": "NaCl", "difficulty": 1}
        ids = []
        for index in range(21):
            row = client.post("/api/questions", headers=teacher, json=payload | {"stem": f"筛选题 {index + 1}"}).json()["data"]
            ids.append(row["id"])
            assert client.patch(f"/api/questions/{row['id']}/status", headers=teacher,
                                json={"status": "approved"}).status_code == 200
        foreign = client.post("/api/questions", headers=colleague, json=payload).json()["data"]["id"]
        url = f"/api/questions/{foreign}"
        assert client.put(url, headers=teacher, json=payload).status_code == 403
        assert client.delete(url, headers=teacher).status_code == 403
        assert client.patch(url + "/status", headers=teacher, json={"status": "approved"}).status_code == 403
        assert client.get("/api/questions", headers=student).status_code == 403
        filters = "/api/questions?difficulty=1&status=approved&keyword=筛选题"
        first = client.get(filters + "&page=1", headers=teacher).json()["data"]
        last = client.get(filters + "&page=2", headers=teacher).json()["data"]
        assert first["total"] == last["total"] == 21
        assert [row["id"] for row in first["items"]] == ids[:20]
        assert [row["id"] for row in last["items"]] == ids[20:]
        assert first["items"][0]["answer"] == "NaCl"
        assert isinstance(client.get(filters, headers=teacher).json()["data"], list)
        search = "/api/student/questions?keyword=筛选题"
        assert client.get(search, headers=student).json()["data"]["total"] == 21
        client.patch(url + "/status", headers=colleague, json={"status": "pending"})
        assert client.get(search, headers=student).json()["data"]["total"] == 21
        client.patch(url + "/status", headers=colleague, json={"status": "approved"})
        results = client.get(search + "&page=2", headers=student).json()["data"]
        assert results["total"] == 22
        assert all(set(row) == {"stem", "type", "options"} for row in results["items"])
        assert client.get(filters + "&page=1", headers=teacher).json()["data"]["total"] == 21


def test_student_search_excludes_only_own_active_exam_questions(school):
    client, _, teacher, student = school
    other = auth(client, "student02")
    url = "/api/student/questions"
    assert client.get(url).status_code == 401
    assert client.get(url, headers=teacher).status_code == 403
    visible = data(client.get(url, headers=student))
    _, attempt = prepare(client, teacher, student)
    data(client.post(attempt + "/start", headers=student))
    assert data(client.get(url, headers=student))["total"] == visible["total"] - 1
    assert data(client.get(url, headers=other)) == visible
    data(client.post(attempt + "/submit", headers=student, json={"answers": {"1": "A"}}))
    assert data(client.get(url, headers=student)) == visible
