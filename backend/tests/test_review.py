from datetime import datetime, timedelta, timezone

from sqlalchemy import insert, select, update

from backend.app.exam_tables import exam_attempts, exam_papers, exam_question_responses
from backend.app.storage import database_engine, migrate, questions, seed_accounts, seed_questions, users, utcnow
from backend.tests.conftest import auth
from backend.app.review_tables import review_responses, review_tasks
from backend.tests.test_exams import data, prepare, school


def test_review_migration_preserves_history_without_enqueuing(database):
    engine = database_engine(database)
    with engine.begin() as connection:
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        migrate(connection, "05_exam_workflow")
        teacher = seed_accounts(connection)
        seed_questions(connection, teacher)
        student = connection.scalar(select(users.c.id).where(users.c.username == "student01"))
        connection.execute(insert(exam_papers).values(id=1, name="旧卷", created_by=teacher, status="published"))
        connection.execute(insert(exam_attempts).values(
            id=1, paper_id=1, student_id=student, class_id=1, published_by=teacher,
            published_at=utcnow(), submitted_at=utcnow(), graded_at=utcnow(), status="graded", score=0,
        ))
        connection.execute(insert(exam_question_responses).values(
            attempt_id=1, question_id=1, answer="B", correct=False,
        ))
        before = connection.execute(select(questions).order_by(questions.c.id)).all()
        migrate(connection, "07_spaced_review")
        assert connection.execute(select(questions).order_by(questions.c.id)).all() == before
        assert connection.execute(select(exam_question_responses)).one() == (1, 1, "B", False)
        assert connection.exec_driver_sql("SELECT count(*) FROM review_tasks").scalar_one() == 0
        assert connection.exec_driver_sql("SELECT knowledge_tag FROM questions ORDER BY id").scalars().all() == [
            "氧化还原", "氧化还原", "氧化还原反应",
        ]
        assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []


def test_grading_rolls_back_schedule_and_retries_original_answers(school, monkeypatch):
    from backend.app import review

    client, engine, teacher, student = school
    _, attempt = prepare(client, teacher, student)
    data(client.post(attempt + "/start", headers=student))
    original_schedule = review.schedule_exam_mistakes

    def fail_after_schedule(*args):
        original_schedule(*args)
        raise RuntimeError("schedule failed")

    monkeypatch.setattr(review, "schedule_exam_mistakes", fail_after_schedule)
    assert client.post(attempt + "/submit", headers=student, json={"answers": {"1": "B"}}).status_code == 500
    with engine.connect() as connection:
        assert connection.execute(select(review_tasks)).all() == []
        assert connection.execute(select(exam_question_responses)).one()[2:] == ("B", None)

    monkeypatch.setattr(review, "schedule_exam_mistakes", original_schedule)
    result = data(client.post(attempt + "/retry-grading", headers=student))
    assert result["score"] == 0
    assert result["questions"][0]["student_answer"] == "B"
    assert client.post(attempt + "/retry-grading", headers=student).status_code == 400
    with engine.connect() as connection:
        assert connection.execute(select(review_tasks.c.level)).scalar_one() == 0


def test_review_progress_and_wrong_history(school):
    client, engine, teacher, student = school
    _, attempt = prepare(client, teacher, student)
    data(client.post(attempt + "/start", headers=student))
    data(client.post(attempt + "/submit", headers=student, json={"answers": {"1": "B"}}))
    due_url = "/api/student/review"
    question_url = due_url + "/1"
    assert data(client.get(due_url, headers=student))["total"] == 0
    with engine.begin() as connection:
        connection.execute(update(review_tasks).values(due_at=utcnow() - timedelta(days=1)))
    assert data(client.get(due_url, headers=student))["items"][0]["question_id"] == 1
    assert set(data(client.get(question_url, headers=student))) == {"stem", "type", "options"}
    assert client.get(question_url, headers=auth(client, "student02")).status_code == 403
    assert client.post(question_url, headers=auth(client, "student02"), json={"answer": "A"}).status_code == 403

    def answer(value):
        return data(client.post(question_url, headers=student, json={"answer": value}))

    first = answer("A")
    assert first["level"] == 1 and first["previous_answer"] == "B"
    assert (datetime.fromisoformat(first["due_at"]) - utcnow()).days == 2
    assert answer("C")["level"] == 0
    assert [answer("A")["level"] for _ in range(5)] == [1, 2, 3, 4, 5]
    assert answer("B")["due_at"] is None
    assert answer("A")["level"] == 5
    assert data(client.get("/api/student/mistakes?queued=true", headers=student)) == []
    assert data(client.get("/api/student/mistakes?source=review", headers=student))[0]["student_answer"] == "B"
    assert data(client.get("/api/student/mistakes?source=exam", headers=student))[0]["student_answer"] == "B"
    _, retake = prepare(client, teacher, student)
    data(client.post(retake + "/start", headers=student))
    data(client.post(retake + "/submit", headers=student, json={"answers": {"1": "B"}}))
    with engine.connect() as connection:
        assert connection.execute(select(review_tasks.c.level)).scalar_one() == 0
    with engine.begin() as connection:
        connection.execute(review_tasks.delete())
    assert answer("C")["level"] is None
    assert answer("A")["level"] is None
    assert data(client.get("/api/student/mistakes", headers=student))[0]["student_answer"] == "C"


def test_review_protects_question_during_exam_and_recovers_afterwards(school):
    client, engine, teacher, student = school
    _, first = prepare(client, teacher, student, three=True)
    data(client.post(first + "/start", headers=student))
    data(client.post(first + "/submit", headers=student, json={"answers": {"1": "B", "2": "错"}}))
    with engine.begin() as connection:
        connection.execute(update(review_tasks).values(due_at=utcnow() - timedelta(days=1)))
    url = "/api/student/review/1"
    data(client.get(url, headers=student))
    _, second = prepare(client, teacher, student)
    data(client.post(second + "/start", headers=student))
    assert client.get(url, headers=student).status_code == 403
    assert client.post(url, headers=student, json={"answer": "A"}).status_code == 403
    for suffix in ("", "?source=exam", "?queued=true"):
        assert 1 not in {row["question_id"] for row in data(client.get("/api/student/mistakes" + suffix, headers=student))}
    due_ids = {row["question_id"] for row in data(client.get("/api/student/review", headers=student))["items"]}
    assert due_ids == {2, 3}
    with engine.connect() as connection:
        assert connection.execute(select(review_responses)).all() == []
    data(client.post(second + "/submit", headers=student, json={"answers": {"1": "A"}}))
    assert data(client.post(url, headers=student, json={"answer": "A"}))["level"] == 1


def test_late_grading_keeps_progress_and_weak_points_exclude_review(school, monkeypatch):
    from backend.app import review

    client, engine, teacher, student = school
    _, late = prepare(client, teacher, student)
    _, recent = prepare(client, teacher, student)
    data(client.post(late + "/start", headers=student))
    with monkeypatch.context() as patch:
        def fail(*args):
            raise RuntimeError("late grading")

        patch.setattr(review, "schedule_exam_mistakes", fail)
        assert client.post(late + "/submit", headers=student, json={"answers": {"1": "B"}}).status_code == 500
    data(client.post(recent + "/start", headers=student))
    data(client.post(recent + "/submit", headers=student, json={"answers": {"1": "C"}}))
    weak = "/api/student/weak-points"
    assert data(client.get(weak, headers=student)) == []
    data(client.post("/api/student/review/1", headers=student, json={"answer": "A"}))
    with engine.connect() as connection:
        before = connection.execute(select(review_tasks)).one()
    data(client.post(late + "/retry-grading", headers=student))
    with engine.connect() as connection:
        assert connection.execute(select(review_tasks)).one() == before
    assert data(client.get(weak, headers=student)) == [
        {"id": 1, "name": "氧化还原", "attempt_count": 2, "wrong_count": 2, "error_rate": 1.0},
    ]


def test_review_due_uses_local_date_not_exact_time(school, monkeypatch):
    from backend.app import review

    client, engine, teacher, student = school
    _, attempt = prepare(client, teacher, student, three=True)
    data(client.post(attempt + "/start", headers=student))
    data(client.post(attempt + "/submit", headers=student, json={"answers": {}}))
    local_minutes = datetime(2026, 12, 8, 0, 10).astimezone()
    list_due = review.due_list
    monkeypatch.setattr(review, "due_list", lambda conn, student_id, now, page:
                        list_due(conn, student_id, local_minutes, page))
    with engine.begin() as connection:
        for question_id, due_at in (
            (1, datetime(2026, 12, 8, 23, 50)),
            (2, datetime(2026, 12, 7, 23, 50)),
            (3, datetime(2026, 12, 9)),
        ):
            connection.execute(update(review_tasks).where(review_tasks.c.question_id == question_id).values(
                due_at=due_at.astimezone(timezone.utc),
            ))
    items = data(client.get("/api/student/review", headers=student))["items"]
    assert [(item["question_id"], item["level"]) for item in items] == [(2, 0), (1, 0)]


def test_mistakes_are_paginated_after_filtering_and_deduplication(school):
    client, engine, _, student = school
    with engine.begin() as connection:
        owner = connection.scalar(select(users.c.id).where(users.c.username == "teacher01"))
        learner = connection.scalar(select(users.c.id).where(users.c.username == "student01"))
        question_ids = connection.scalars(insert(questions).returning(questions.c.id), [
            dict(stem=f"分页错题 {index}", type="fill", options=[], answer="A", explanation=None,
                 difficulty=2, status="approved", created_by=owner, created_at=utcnow())
            for index in range(21)
        ]).all()
        for index in range(2):
            paper_id = connection.scalar(insert(exam_papers).values(
                name=f"错题分页卷 {index + 1}", status="published", created_by=owner,
            ).returning(exam_papers.c.id))
            attempt_id = connection.scalar(insert(exam_attempts).values(
                paper_id=paper_id, student_id=learner, class_id=1, published_by=owner,
                status="graded", score=0, published_at=utcnow(), submitted_at=utcnow(), graded_at=utcnow(),
            ).returning(exam_attempts.c.id))
            connection.execute(insert(exam_question_responses), [
                {"attempt_id": attempt_id, "question_id": question_id, "answer": "B", "correct": False}
                for question_id in question_ids
            ])
    path = "/api/student/mistakes"
    first = data(client.get(path, headers=student, params={"source": "exam", "page": 1}))
    second = data(client.get(path, headers=student, params={"source": "exam", "page": 2}))
    assert first["total"] == second["total"] == 21
    assert [row["question_id"] for row in first["items"] + second["items"]] == sorted(question_ids, reverse=True)
    assert {row["source"]["attempt_id"] for row in first["items"] + second["items"]} == {attempt_id}
    assert data(client.get(path, headers=student, params={"source": "practice", "page": 1})) == {"items": [], "total": 0}
