from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from fastapi.testclient import TestClient
from pwdlib import PasswordHash
from sqlalchemy import insert, select, update

from backend.app import exams
from backend.app.exam_tables import exam_attempts, exam_question_responses
from backend.tests.conftest import create_demo_app as create_app
from backend.app.storage import classes, database_engine, migrate, questions, seed_accounts, users
from backend.tests.conftest import auth
from backend.tests.report_data import seed_report_scenario

TEACHER = "/api/teacher/exams"
STUDENT = "/api/student/exams"


def data(response, status=200):
    assert response.status_code == status, response.json()
    return response.json()["data"]


@pytest.fixture
def school(database):
    with TestClient(create_app(database)) as client:
        yield client, database_engine(database), auth(client), auth(client, "student01")


def create_paper(client, teacher, name="周测"):
    return data(client.post(TEACHER, headers=teacher, json={"name": name}), 201)["id"]


def add(client, teacher, paper, question=1):
    return client.put(f"{TEACHER}/{paper}/questions/{question}", headers=teacher)


def publish(client, teacher, paper, classroom=1):
    return client.post(f"{TEACHER}/{paper}/classes/{classroom}/publication", headers=teacher)


def prepare(client, teacher, student, *, three=False):
    paper = create_paper(client, teacher)
    data(add(client, teacher, paper))
    if three:
        for question in (2, 3):
            data(client.patch(f"/api/questions/{question}/status", headers=teacher, json={"status": "approved"}))
            data(add(client, teacher, paper, question))
    data(publish(client, teacher, paper))
    row = next(row for row in data(client.get(STUDENT, headers=student))["items"] if row["paper_id"] == paper)
    return paper, f"{STUDENT}/{row['id']}"


def test_upgrade_preserves_p0(database):
    engine = database_engine(database)
    with engine.begin() as connection:
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        migrate(connection, "03_identity")
        teacher = seed_accounts(connection)
        connection.execute(insert(questions).values(stem="旧题", type="fill", options=[], answer="NaCl",
                                                    difficulty=1, status="draft", created_by=teacher,
                                                    created_at=exams.utcnow()))
    with TestClient(create_app(database)) as client:
        rows = data(client.get("/api/questions", headers=auth(client)))
        assert [(row["id"], row["stem"], row["created_by"]) for row in rows] == [(1, "旧题", teacher)]
        assert create_paper(client, auth(client)) == 1


def test_references_preview_and_lock(school):
    client, _, teacher, _ = school
    paper = create_paper(client, teacher)
    assert publish(client, teacher, paper).status_code == 400
    assert add(client, teacher, paper, 2).status_code == 400
    for _ in range(2):
        preview = data(add(client, teacher, paper))["questions"]
        assert set(preview[0]) == {"id", "stem", "options", "type"}
        assert len(data(add(client, teacher, paper))["questions"]) == 1
        data(client.delete(f"{TEACHER}/{paper}/questions/1", headers=teacher))
    assert "1 份" in client.delete("/api/questions/1", headers=teacher).json()["error"]["message"]
    second = create_paper(client, teacher)
    data(add(client, teacher, second))
    assert "2 份" in client.delete("/api/questions/1", headers=teacher).json()["error"]["message"]
    data(publish(client, teacher, second))
    assert client.delete(f"{TEACHER}/{second}/questions/1", headers=teacher).status_code == 400


def test_publication_and_transfer(school):
    client, engine, teacher, student = school
    paper = create_paper(client, teacher)
    data(add(client, teacher, paper))
    with engine.begin() as connection:
        classroom = connection.scalar(insert(classes).values(name="二班", teacher_id=1).returning(classes.c.id))
    assert publish(client, teacher, paper, classroom).status_code == 400
    with ThreadPoolExecutor(2) as pool:
        calls = [pool.submit(publish, client, teacher, paper) for _ in range(2)]
        assert sorted(data(call.result())["recipient_count"] for call in calls) == [0, 2]
    first = data(client.get(STUDENT, headers=student))["items"][0]
    with engine.begin() as connection:
        connection.execute(update(users).where(users.c.id == first["student_id"]).values(class_id=classroom))
    assert data(publish(client, teacher, paper, classroom))["recipient_count"] == 0
    assert data(client.get(STUDENT, headers=student))["items"] == [first]
    assert data(client.get(f"{TEACHER}/{paper}/classes/{classroom}/results", headers=teacher))["items"] == []
    with engine.begin() as connection:
        second_teacher = connection.scalar(insert(users).values(
            username="teacher02", name="老师二", role="teacher",
            password_hash=PasswordHash.recommended().hash("chemai123"),
        ).returning(users.c.id))
        connection.execute(update(classes).where(classes.c.id == 1).values(teacher_id=second_teacher))
    colleague = auth(client, "teacher02")
    assert publish(client, teacher, paper).status_code == 403
    assert publish(client, colleague, paper).status_code == 403
    for headers in (teacher, colleague):
        assert client.get(f"{TEACHER}/{paper}/classes/1/results", headers=headers).status_code == 403
        assert client.get(f"/api/teacher/students/{first['student_id']}/mistakes",
                          headers=headers).status_code == 403


@pytest.mark.parametrize(("answers", "score"), [
    ({"1": " A ", "2": "３Ｆｅ＋２Ｏ２→Ｆｅ３Ｏ４", "3": "b、a"}, 100.0),
    ({"1": "a", "2": "3Fe + 2O2 → Fe3O4", "3": "BA"}, 66.7),
    ({"1": "A", "2": "3fe + 2O2 → Fe3O4", "3": "A"}, 33.3),
    ({"1": "A", "3": "ABC"}, 33.3),
])
def test_submit_and_grade(school, answers, score):
    client, _, teacher, student = school
    paper, url = prepare(client, teacher, student, three=True)
    other = auth(client, "student02")
    assert client.post(url + "/start", headers=other).status_code == 403
    assert client.get(url + "/result", headers=other).status_code == 403
    assert client.post(url + "/submit", headers=student, json={"answers": answers}).status_code == 400
    first = data(client.post(url + "/start", headers=student))
    assert data(client.post(url + "/start", headers=student)) == first
    assert all(set(row) == {"stem", "type", "options"} for row in first["questions"])
    assert client.post(url + "/submit", headers=student, json={"answers": {"999": "A"}}).status_code == 400
    result = data(client.post(url + "/submit", headers=student, json={"answers": answers}))
    assert result["status"] == "graded"
    assert result["submitted_at"].endswith(("+00:00", "Z"))
    assert result["score"] == score
    assert [row["student_answer"] for row in result["questions"]] == [answers.get(str(i), "") for i in (1, 2, 3)]
    report = data(client.get(f"{TEACHER}/{paper}/classes/1/results", headers=teacher))
    assert report["average_score"] == score
    assert report["graded_count"] == 1
    assert next(row for row in report["items"] if row["status"] == "graded")["questions"] == result["questions"]
    assert client.post(url + "/submit", headers=student, json={"answers": {}}).status_code == 400
    assert client.post(url + "/retry-grading", headers=student).status_code == 400


def test_grading_failure_and_concurrent_submit(school, monkeypatch):
    client, engine, teacher, student = school
    paper, url = prepare(client, teacher, student, three=True)
    assert client.post(url + "/retry-grading", headers=student).status_code == 400
    data(client.post(url + "/start", headers=student))
    grading_started = Event()
    release_grading = Event()
    original_check = exams.is_correct

    # 让首次请求在判分事务内失败，并通过独立连接核对回滚结果。
    def fail_on_second(kind, expected, answer):
        if kind == "fill":
            grading_started.set()
            assert release_grading.wait(10)
            raise RuntimeError("故障注入")
        return original_check(kind, expected, answer)

    monkeypatch.setattr(exams, "is_correct", fail_on_second)
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(client.post, url + "/submit", headers=student, json={"answers": {"1": "A"}})
        try:
            assert grading_started.wait(10)
            submitted = data(client.get(url + "/result", headers=student))
            assert submitted["status"] == "submitted"
            assert submitted["score"] is None
            duplicate = pool.submit(client.post, url + "/submit", headers=student, json={"answers": {"1": "B"}})
            assert duplicate.result(timeout=3).status_code == 400
        finally:
            release_grading.set()
        assert first.result().status_code == 500
    with engine.connect() as connection:
        assert connection.scalars(select(exam_question_responses.c.correct)).all() == [None, None, None]
    report = data(client.get(f"{TEACHER}/{paper}/classes/1/results", headers=teacher))
    assert report["average_score"] is None
    assert client.post(url + "/retry-grading", headers=student, json={"answers": {"1": "B"}}).status_code == 422
    monkeypatch.setattr(exams, "is_correct", original_check)
    recovered = data(client.post(url + "/retry-grading", headers=student))
    assert recovered["submitted_at"] == submitted["submitted_at"]
    assert recovered["score"] == 33.3


def test_exam_list_pagination(school):
    client, _, teacher, student = school
    for index in range(21):
        paper = create_paper(client, teacher, f"周测 {index + 1}")
        data(add(client, teacher, paper))
        data(publish(client, teacher, paper))
    for path, headers in ((TEACHER, teacher), (STUDENT, student)):
        first = data(client.get(path + "?page=1", headers=headers))
        last = data(client.get(path + "?page=2", headers=headers))
        assert first["total"] == last["total"] == 21
        assert len(first["items"]) == 20
        assert [row["name"] for row in last["items"]] == ["周测 1"]


def test_student_attempt_priority_before_pagination(school):
    client, engine, teacher, student = school
    for index in range(23):
        paper = create_paper(client, teacher, f"排序 {index}")
        data(add(client, teacher, paper))
        data(publish(client, teacher, paper))
    with engine.begin() as connection:
        student_id = connection.scalar(select(users.c.id).where(users.c.username == "student01"))
        ids = connection.scalars(select(exam_attempts.c.id).where(
            exam_attempts.c.student_id == student_id,
        ).order_by(exam_attempts.c.id)).all()
        connection.execute(update(exam_attempts).where(exam_attempts.c.id.in_(ids[2:])).values(
            status="graded", score=0,
        ))
        connection.execute(update(exam_attempts).where(exam_attempts.c.id == ids[1]).values(
            status="in_progress",
        ))

    first, second = [data(client.get(f"{STUDENT}?page={page}", headers=student)) for page in (1, 2)]
    assert first["total"] == second["total"] == len(ids)
    assert [row["id"] for row in first["items"] + second["items"]] == [ids[1], ids[0], *reversed(ids[2:])]


def test_publish_and_paper_edits_are_consistent(school):
    client, _, teacher, student = school
    paper = create_paper(client, teacher)
    data(add(client, teacher, paper))
    data(client.patch("/api/questions/2/status", headers=teacher, json={"status": "approved"}))
    data(client.patch("/api/questions/3/status", headers=teacher, json={"status": "approved"}))
    data(add(client, teacher, paper, 2))
    with ThreadPoolExecutor(3) as pool:
        publishing = pool.submit(publish, client, teacher, paper)
        adding = pool.submit(add, client, teacher, paper, 3)
        removing = pool.submit(client.delete, f"{TEACHER}/{paper}/questions/2", headers=teacher)
        data(publishing.result())
        added = adding.result()
        removed = removing.result()
    assert added.status_code in (200, 400)
    assert removed.status_code in (200, 400)
    expected = [1] + ([2] if removed.status_code == 400 else []) + ([3] if added.status_code == 200 else [])
    preview = data(client.get(f"{TEACHER}/{paper}", headers=teacher))
    assert [row["id"] for row in preview["questions"]] == expected
    attempt = data(client.get(STUDENT, headers=student))["items"][0]
    assert data(client.post(f"{STUDENT}/{attempt['id']}/start", headers=student))["question_ids"] == expected


def test_late_grading_preserves_latest_wrong_answer(school, monkeypatch):
    client, _, teacher, student = school
    original_check = exams.is_correct

    def fail(*_args):
        raise RuntimeError("故障注入")

    _, earlier = prepare(client, teacher, student)
    data(client.post(earlier + "/start", headers=student))
    monkeypatch.setattr(exams, "is_correct", fail)
    assert client.post(earlier + "/submit", headers=student, json={"answers": {"1": "B"}}).status_code == 500
    monkeypatch.setattr(exams, "is_correct", original_check)

    later_paper, later = prepare(client, teacher, student)
    data(client.post(later + "/start", headers=student))
    later_result = data(client.post(later + "/submit", headers=student, json={"answers": {"1": "C"}}))
    data(client.post(earlier + "/retry-grading", headers=student))
    _, correct = prepare(client, teacher, student)
    data(client.post(correct + "/start", headers=student))
    data(client.post(correct + "/submit", headers=student, json={"answers": {"1": "A"}}))

    mistakes = data(client.get("/api/student/mistakes", headers=student))
    assert len(mistakes) == 1
    assert mistakes[0]["student_answer"] == "C"
    assert mistakes[0]["source"]["paper_id"] == later_paper
    teacher_mistakes = data(client.get(
        f"/api/teacher/students/{later_result['student_id']}/mistakes", headers=teacher,
    ))
    assert teacher_mistakes == mistakes


def test_exam_candidates_filter_and_order_before_pagination(school):
    client, engine, teacher, student = school
    _, outside_paper = seed_report_scenario(engine)
    paper = create_paper(client, teacher)
    with engine.begin() as connection:
        teacher_id = connection.scalar(select(users.c.id).where(users.c.username == "teacher01"))
        colleague_id = connection.scalar(select(users.c.id).where(users.c.username == "report-colleague"))
        first = connection.scalar(select(questions.c.id).where(questions.c.stem == "报告题01"))
        connection.execute(insert(questions), [
            {"stem": name, "type": "fill", "options": [], "answer": "NaCl", "difficulty": level,
             "status": status, "created_by": owner, "created_at": exams.utcnow()}
            for name, level, status, owner in [
                ("报告题22", 2, "approved", teacher_id), ("报告题未审核", 2, "draft", teacher_id),
                ("报告题其他难度", 3, "approved", teacher_id), ("报告题同事", 2, "approved", colleague_id),
            ]
        ])
    data(add(client, teacher, paper, first))
    url = "/api/teacher/exam-candidates"
    query = {"paper_id": paper, "keyword": "报告题", "difficulty": 2}
    first_page = data(client.get(url, headers=teacher, params=query))
    second_page = data(client.get(url, headers=teacher, params=query | {"page": 2}))
    assert first_page["total"] == second_page["total"] == 22
    assert [row["stem"] for row in first_page["items"]] == [f"报告题{index:02}" for index in range(2, 22)]
    assert [row["stem"] for row in second_page["items"]] == ["报告题22", "报告题01"]
    by_topic = data(client.get(url, headers=teacher, params={"keyword": "分页知识点21"}))
    assert [row["stem"] for row in by_topic["items"]] == ["报告题21"]
    assert client.get(url, headers=teacher, params={"paper_id": outside_paper}).status_code == 403
    assert client.get(url, headers=student).status_code == 403
