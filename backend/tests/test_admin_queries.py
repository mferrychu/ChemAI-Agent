import pytest
from fastapi.testclient import TestClient

from backend.tests.conftest import create_demo_app as create_app
from backend.app.storage import database_engine
from backend.tests.admin_data import seed_admin_scenario
from backend.tests.conftest import auth

ADMIN = "/api/admin"


@pytest.fixture
def scenario(database):
    with TestClient(create_app(database)) as client:
        engine = database_engine(database)
        try:
            data = seed_admin_scenario(engine)
            yield client, auth(client, "admin"), data, database
        finally:
            engine.dispose()


def read(client, path, headers, **params):
    response = client.get(path, headers=headers, params=params)
    assert response.status_code == 200, response.text
    return response.json()["data"]


def test_admin_query_authorization(scenario):
    client, admin, ids, _ = scenario
    class_id, paper_id, student_id = (ids[key] for key in ("original_class", "paper", "student01"))
    paths = [
        "/people", f"/classes/{class_id}", f"/classes/{class_id}/exams",
        f"/classes/{class_id}/exams/{paper_id}/results", f"/students/{student_id}",
        f"/students/{student_id}/practice", f"/students/{student_id}/review",
    ]
    for headers, status in (({}, 401), (auth(client), 403), (auth(client, "student01"), 403)):
        for path in paths:
            denied = client.get(ADMIN + path, headers=headers)
            assert denied.status_code == status
            assert denied.json()["data"] is None
    assert len(read(client, "/api/classes", admin)) == 3
    assert read(client, ADMIN + "/people", admin)["total"] > 0
    for path in (
        "/api/teacher/exams", f"/api/teacher/exams/{paper_id}/classes/{class_id}/publication",
        "/api/student/exams/1/start", "/api/student/exams/1/retry-grading",
        "/api/student/review/1", "/api/student/practice/next", "/api/chat",
    ):
        assert client.post(path, headers=admin).status_code == 403


def test_admin_roster_and_person_filters(scenario):
    client, admin, ids, _ = scenario
    second = ids["second_class"]
    roster = read(client, f"{ADMIN}/classes/{second}", admin)
    assert roster["classroom"]["teacher_name"] == "教师二"
    assert ids["student01"] in {row["id"] for row in roster["items"]}
    assert read(client, f"{ADMIN}/classes/{ids['empty_class']}", admin)["items"] == []
    assert client.get(ADMIN + "/classes/999", headers=admin).status_code == 404

    people = ADMIN + "/people"
    first = read(client, people, admin, name="测试学生", role="student", class_id=ids["original_class"])
    following = read(client, people, admin, name="测试学生", role="student", class_id=ids["original_class"], page=2)
    assert (first["total"], len(first["items"]), len(following["items"])) == (22, 20, 2)
    assert first["items"][-1]["id"] < following["items"][0]["id"]
    assert set(first["items"][0]) == {"id", "name", "username", "role", "class_id", "class_name", "teaching_classes"}
    teachers = read(client, people, admin, role="teacher", class_id=second)
    assert [row["id"] for row in teachers["items"]] == [ids["teacher02"]]
    assert read(client, people, admin, name="%")["items"] == []


def test_admin_exam_history_and_score_projection(scenario):
    client, admin, ids, _ = scenario
    first, second, paper = (ids[key] for key in ("original_class", "second_class", "paper"))
    first_results = f"{ADMIN}/classes/{first}/exams"
    second_results = f"{ADMIN}/classes/{second}/exams"
    original_exams = read(client, first_results, admin)
    assert original_exams["total"] == 6
    original_only = next(row["id"] for row in original_exams["items"] if row["id"] != paper)
    assert [row["id"] for row in read(client, second_results, admin)["items"]] == [paper]
    rows = read(client, f"{first_results}/{paper}/results", admin)["items"]
    assert {row["status"]: row["score"] for row in rows} == {
        "graded": 0.0, "pending": None, "in_progress": None, "submitted": None,
    }
    assert rows[0]["student_id"] == ids["student01"]
    assert rows[0]["submitted_at"] and rows[0]["graded_at"]
    assert set(rows[0]) == {"id", "student_id", "student_name", "status", "score", "submitted_at", "graded_at"}
    assert ids["student01"] not in {
        row["student_id"] for row in read(client, f"{second_results}/{paper}/results", admin)["items"]
    }
    assert client.get(f"{second_results}/{original_only}/results", headers=admin).status_code == 404
    assert client.get(f"{first_results}/{ids['draft']}/results", headers=admin).status_code == 404


def test_admin_student_report_reuses_personal_scope(scenario):
    client, admin, ids, _ = scenario
    url = f"{ADMIN}/students/{ids['student01']}"
    report = read(client, url, admin)["report"]
    assert report == read(client, "/api/student/report", auth(client, "student01"))
    assert [row["score"] for row in report["scores"]] == [64.0, 63.0, 62.0, 61.0, 0.0]
    assert report["has_mastery"]
    empty = read(client, f"{ADMIN}/students/{ids['student02']}", admin)["report"]
    assert not empty["has_records"] and not empty["has_mastery"]
    assert client.get(f"{ADMIN}/students/{ids['teacher01']}", headers=admin).status_code == 404


def test_admin_transfer_and_learning_queries_are_read_only(scenario):
    client, admin, ids, database = scenario
    before = database.read_bytes()
    student_id = ids["student01"]
    first, second = ids["original_class"], ids["second_class"]
    assert student_id not in {row["id"] for row in read(client, f"{ADMIN}/classes/{first}", admin)["items"]}
    assert student_id in {row["id"] for row in read(client, f"{ADMIN}/classes/{second}", admin)["items"]}
    grades = read(client, f"{ADMIN}/classes/{first}/exams/{ids['paper']}/results", admin)
    assert grades["items"][0]["student_id"] == student_id
    path = f"{ADMIN}/students/{student_id}"
    assert read(client, path, admin)["student"]["class_id"] == second
    practice = read(client, path + "/practice", admin)
    later = read(client, path + "/practice", admin, page=2)
    assert practice["total"] == 21 and len(practice["items"]) == 20 and len(later["items"]) == 1
    assert {row["question_id"] for row in practice["items"] + later["items"]} == {1}
    review = read(client, path + "/review", admin)
    assert [(row["question_id"], row["correct"], row["level"]) for row in review["items"]] == [
        (1, True, 1), (2, None, 0),
    ]
    empty = f"{ADMIN}/students/{ids['student02']}"
    assert read(client, empty + "/practice", admin)["total"] == 0
    assert read(client, empty + "/review", admin)["total"] == 0
    assert database.read_bytes() == before
