from datetime import datetime, time, timedelta, timezone

from fastapi.testclient import TestClient

from pwdlib import PasswordHash
from sqlalchemy import insert, select, update

from backend.app import exams
from backend.app.exam_tables import exam_attempts, exam_question_responses
from backend.tests.conftest import create_demo_app as create_app
from backend.app.review_tables import review_tasks
from backend.app.storage import classes, database_engine, users, utcnow
from backend.tests.conftest import auth
from backend.tests.test_exams import add, create_paper, data, prepare, publish, school
from backend.tests.test_practice import add_question, answer, issue
from backend.tests.report_data import seed_report_scenario

PERSONAL = "/api/student/report"
CLASS = "/api/teacher/classes/1/report"


def test_personal_report_partial_data_zero_scores_and_scope(school, monkeypatch):
    client, engine, teacher, student = school
    empty = data(client.get(PERSONAL, headers=student))
    assert not empty["has_records"] and not empty["has_mastery"] and empty["mastery"] == 0
    other_id = auth(client, "student02")
    with engine.connect() as connection:
        student2 = connection.scalar(select(users.c.id).where(users.c.username == "student02"))
    assert client.get(f"{PERSONAL}/{student2}", headers=student).status_code == 403
    assert client.get(PERSONAL, headers=teacher).status_code == 403
    item = add_question(client, teacher, "练习报告用题", 1)
    for value in ("错", "NaCl"):
        data(answer(client, student, issue(client, student, [item["id"]]), value))
    practice_only = data(client.get(PERSONAL, headers=student))
    assert practice_only["has_records"] and practice_only["has_mastery"]
    assert practice_only["mastery"] == 50 and practice_only["scores"] == []
    assert practice_only["weak_points"][0]["wrong_count"] == 1

    for index in range(6):
        _, url = prepare(client, teacher, student)
        data(client.post(url + "/start", headers=student))
        result = data(client.post(url + "/submit", headers=student, json={"answers": {"1": "B" if index == 5 else "A"}}))
        with engine.begin() as connection:
            connection.execute(update(exam_attempts).where(exam_attempts.c.id == result["id"]).values(
                graded_at=utcnow() - timedelta(days=6 - index),
            ))
    _, url = prepare(client, teacher, student)
    data(client.post(url + "/start", headers=student))

    def fail(*args):
        raise RuntimeError("留待补判")

    monkeypatch.setattr(exams, "is_correct", fail)
    assert client.post(url + "/submit", headers=student, json={"answers": {}}).status_code == 500
    report = data(client.get(PERSONAL, headers=student))
    assert [score["score"] for score in report["scores"]] == [100, 100, 100, 100, 0]
    assert report["scores"] == sorted(report["scores"], key=lambda row: row["graded_at"])
    assert data(client.get(PERSONAL, headers=other_id))["has_records"] is False


def test_class_report_aggregates_authorized_history_and_limits_drilldown(school, monkeypatch):
    client, engine, teacher, student = school
    second = auth(client, "student02")
    first_paper, first = prepare(client, teacher, student, three=True)
    data(client.post(first + "/start", headers=student))
    data(client.post(first + "/submit", headers=student, json={"answers": {"1": "B", "2": "3Fe + 2O2 → Fe3O4", "3": "AB"}}))
    second_url = "/api/student/exams/" + str(data(client.get("/api/student/exams", headers=second))["items"][0]["id"])
    data(client.post(second_url + "/start", headers=second))
    data(client.post(second_url + "/submit", headers=second, json={"answers": {"1": "A", "2": "", "3": "AB"}}))
    graded_paper, graded = prepare(client, teacher, student)
    data(client.post(graded + "/start", headers=student))
    data(client.post(graded + "/submit", headers=student, json={"answers": {"1": "A"}}))
    latest_paper, latest = prepare(client, teacher, student)
    data(client.post(latest + "/start", headers=student))
    with monkeypatch.context() as patch:
        def fail(*args):
            raise RuntimeError("等待补判")
        patch.setattr(exams, "is_correct", fail)
        assert client.post(latest + "/submit", headers=student, json={"answers": {}}).status_code == 500
    data(answer(client, student, issue(client, student, [1]), "A"))
    with engine.begin() as connection:
        teacher_id = connection.scalar(select(users.c.id).where(users.c.username == "teacher01"))
        current_id = connection.scalar(select(users.c.id).where(users.c.username == "student01"))
        other_teacher = connection.scalar(insert(users).values(username="teacher02", name="老师二", role="teacher",
                                   password_hash=PasswordHash.recommended().hash("chemai123")).returning(users.c.id))
        other_class = connection.scalar(insert(classes).values(name="其他班", teacher_id=other_teacher)
                                        .returning(classes.c.id))
        empty_class = connection.scalar(insert(classes).values(name="空班", teacher_id=teacher_id)
                                        .returning(classes.c.id))
        moved = connection.scalar(select(users.c.id).where(users.c.username == "student02"))
        connection.execute(update(users).where(users.c.id == moved).values(class_id=other_class))
        colleague_paper = connection.exec_driver_sql(
            "INSERT INTO exam_papers (name, created_by, status) VALUES (?, ?, 'published') RETURNING id",
            ("同事历史卷", other_teacher),
        ).scalar_one()
        connection.execute(insert(exam_attempts).values(
            paper_id=colleague_paper, student_id=moved, class_id=1, published_by=other_teacher,
            published_at=utcnow(), graded_at=utcnow(), status="graded", score=99,
        ))
        for owner, classroom in ((other_teacher, 1), (teacher_id, other_class)):
            outside_paper = connection.exec_driver_sql(
                "INSERT INTO exam_papers (name, created_by, status) VALUES (?, ?, 'published') RETURNING id",
                ("范围外考试", owner),
            ).scalar_one()
            attempt = connection.scalar(insert(exam_attempts).values(
                paper_id=outside_paper, student_id=current_id, class_id=classroom, published_by=owner,
                published_at=utcnow(), graded_at=utcnow(), status="graded", score=99,
            ).returning(exam_attempts.c.id))
            connection.execute(insert(exam_question_responses).values(
                attempt_id=attempt, question_id=1, answer="A", correct=True,
            ))

    initial = data(client.get(CLASS, headers=teacher))
    assert initial["selected_exam"] == latest_paper and initial["exam_count"] == 3
    assert initial["exam"]["submitted"] == 1 and initial["exam"]["pending"] == 1
    assert initial["exam"]["questions"]["items"][0]["correct_rate"] is None
    first_report = data(client.get(CLASS, headers=teacher, params={"paper_id": first_paper}))
    assert first_report["exam"]["submitted"] == 2
    assert [row["correct_rate"] for row in first_report["exam"]["questions"]["items"]] == [0.5, 0.5, 1]
    knowledge = data(client.get(CLASS, headers=teacher, params={"view": "knowledge", "paper_id": first_paper}))
    oxid = next(row for row in knowledge["knowledge_points"]["items"] if row["name"] == "氧化还原")
    assert (oxid["attempt_count"], oxid["wrong_count"], oxid["error_rate"]) == (5, 2, 0.4)
    students = knowledge["students"]["items"]
    assert [row["wrong_count"] for row in students] == [1, 1]
    assert students[1]["can_drill_down"] is False
    assert [row["score"] for row in students] == [100, 66.7]
    assert client.get(CLASS, headers=teacher, params={"paper_id": colleague_paper}).status_code == 403
    assert client.get(CLASS, headers=auth(client, "teacher02")).status_code == 403
    assert client.get(f"/api/teacher/classes/{other_class}/report", headers=teacher).status_code == 403
    assert data(client.get(f"/api/teacher/classes/{empty_class}/report", headers=teacher))["exam"] is None
    assert client.get(f"/api/teacher/classes/1/students/{moved}/report", headers=teacher).status_code == 403
    current = students[0]["id"]
    detail = data(client.get(f"/api/teacher/classes/1/students/{current}/report", headers=teacher))
    assert [row["paper_id"] for row in detail["scores"]] == [first_paper, graded_paper]
    assert detail["has_mastery"] and detail["mastery"] == 66.7
    assert [(point["attempt_count"], point["wrong_count"]) for point in detail["weak_points"]] == [(3, 1)]


def test_teacher_due_count_intersects_authorized_mistakes(database):
    now = datetime(2026, 10, 15, 12, tzinfo=timezone.utc)
    cutoff = datetime.combine(now.astimezone().date() + timedelta(days=1), time.min).astimezone(timezone.utc)
    with TestClient(create_app(database, clock=lambda: now)) as client:
        teacher, student = auth(client), auth(client, "student01")
        engine = database_engine(database)
        with engine.connect() as connection:
            student_id = connection.scalar(select(users.c.id).where(users.c.username == "student01"))
        url = f"{CLASS.rsplit('/', 1)[0]}/students/{student_id}/report"
        first = data(client.get(url, headers=teacher))
        assert not first["has_mastery"] and first["due_count"] == 0

        _, attempt = prepare(client, teacher, student, three=True)
        data(client.post(attempt + "/start", headers=student))
        data(client.post(attempt + "/submit", headers=student, json={"answers": {}}))
        _, attempt = prepare(client, teacher, student)
        data(client.post(attempt + "/start", headers=student))
        data(client.post(attempt + "/submit", headers=student, json={"answers": {}}))

        protected = create_paper(client, teacher)
        data(add(client, teacher, protected, 2))
        data(publish(client, teacher, protected))
        attempt_id = next(row["id"] for row in data(client.get("/api/student/exams", headers=student))["items"]
                          if row["paper_id"] == protected)
        data(client.post(f"/api/student/exams/{attempt_id}/start", headers=student))

        outside = add_question(client, teacher, "其他来源待复习", 1)["id"]
        with engine.begin() as connection:
            connection.execute(update(review_tasks).values(due_at=cutoff - timedelta(seconds=1)))
            connection.execute(update(review_tasks).where(review_tasks.c.question_id == 3).values(due_at=cutoff))
            connection.execute(insert(review_tasks).values(
                student_id=student_id, question_id=outside, level=0, event_at=now, due_at=now,
            ))
        report = data(client.get(url, headers=teacher))
        assert report["due_count"] == 1
        assert report["has_mastery"] and report["mastery"] == 0
        assert [row["score"] for row in report["scores"]] == [0, 0]


def test_class_report_paginates_exams_participants_and_question_rates(school):
    client, engine, teacher, _ = school
    papers, outside_paper = seed_report_scenario(engine)
    first = data(client.get(CLASS, headers=teacher))
    assert first["exam_count"] == first["exams"]["total"] == 21
    assert first["selected_exam"] == papers[-1]
    assert [item["id"] for item in first["exams"]["items"]] == list(reversed(papers[1:]))
    assert len(first["exam"]["participants"]["items"]) == len(first["exam"]["questions"]["items"]) == 20
    second = data(client.get(CLASS, headers=teacher, params={
        "exams_page": 2, "participants_page": 2, "questions_page": 2,
    }))
    assert [item["id"] for item in second["exams"]["items"]] == papers[:1]
    assert second["selected_exam"] == first["selected_exam"]
    assert second["exam"]["submitted"] == first["exam"]["submitted"] == 22
    participants = second["exam"]["participants"]
    assert participants["total"] == 22
    assert [item["name"] for item in participants["items"]] == ["报告学生19", "报告学生20"]
    rates = second["exam"]["questions"]
    assert rates["total"] == 21
    assert [(row["position"], row["correct_rate"], row["graded_count"]) for row in rates["items"]] == [(21, 1 / 22, 22)]
    empty = data(client.get(CLASS, headers=teacher, params={"questions_page": 3}))
    assert empty["exam"]["questions"] == {"items": [], "total": 21} and empty["exam"]["has_graded"]
    assert data(client.get(CLASS, headers=teacher, params={"paper_id": papers[0]}))["selected_exam"] == papers[0]
    assert client.get(CLASS, headers=teacher, params={"paper_id": outside_paper}).status_code == 403
    assert client.get(CLASS, headers=teacher, params={"questions_page": 0}).status_code == 422


def test_knowledge_report_paginates_aggregate_points_and_historical_students(school):
    client, engine, teacher, _ = school
    seed_report_scenario(engine)
    first = data(client.get(CLASS, headers=teacher, params={"view": "knowledge"}))
    second = data(client.get(CLASS, headers=teacher, params={"view": "knowledge", "points_page": 2, "students_page": 2}))
    assert "exam" not in first
    assert first["exam_count"] == second["exam_count"] == 21
    assert [item["name"] for item in first["knowledge_points"]["items"]] == [
        f"分页知识点{index:02}" for index in range(1, 21)
    ]
    assert first["knowledge_points"]["total"] == second["knowledge_points"]["total"] == 21
    point, = second["knowledge_points"]["items"]
    assert (point["name"], point["attempt_count"], point["wrong_count"]) == ("分页知识点21", 22, 21)
    assert first["students"]["total"] == second["students"]["total"] == 22
    assert [(row["name"], row["can_drill_down"], row["wrong_count"]) for row in second["students"]["items"]] == [
        ("报告学生19", True, 21), ("报告学生20", False, 21),
    ]
