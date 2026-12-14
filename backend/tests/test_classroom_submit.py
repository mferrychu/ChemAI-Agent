from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from time import monotonic

from fastapi.testclient import TestClient
from sqlalchemy import func, insert, select

from backend.app.exam_tables import exam_question_responses
from backend.tests.conftest import create_demo_app as create_app
from backend.app.storage import database_engine, questions, users, utcnow
from backend.tests.conftest import auth
from backend.tests.test_exams import STUDENT, TEACHER, add, create_paper, data, publish


def test_sixty_students_submit_the_same_thirty_question_exam(database):
    with TestClient(create_app(database)) as client:
        engine = database_engine(database)
        with engine.begin() as connection:
            password_hash = connection.scalar(select(users.c.password_hash).where(users.c.username == "student01"))
            connection.execute(insert(users), [
                dict(username=f"practice-{i}", name=f"学生 {i}", role="student", class_id=1,
                     password_hash=password_hash) for i in range(58)
            ])
            question_ids = connection.execute(insert(questions).returning(questions.c.id), [
                dict(stem=f"验收题 {i}", type="single", options=["正确", "错误"], answer="A",
                     difficulty=1, status="approved", created_by=1, created_at=utcnow())
                for i in range(30)
            ]).scalars().all()

        teacher = auth(client)
        paper = create_paper(client, teacher)
        for question in question_ids:
            data(add(client, teacher, paper, question))
        assert data(publish(client, teacher, paper))["recipient_count"] == 60
        usernames = ["student01", "student02"] + [f"practice-{i}" for i in range(58)]

        def start(username):
            headers = auth(client, username)
            [row] = data(client.get(STUDENT, headers=headers))["items"]
            url = f"{STUDENT}/{row['id']}"
            assert data(client.post(url + "/start", headers=headers))["question_ids"] == question_ids
            return headers, url

        with ThreadPoolExecutor(max_workers=4) as pool:
            sessions = list(pool.map(start, usernames))
        ready = Barrier(60)

        def submit(index):
            headers, url = sessions[index]
            markers = ["A" if index & (1 << bit) else "B" for bit in range(6)]
            expected = markers + ["A"] * 9 + ["B"] * 14 + [""]
            answers = {str(q): a for q, a in zip(question_ids, expected) if a}
            ready.wait(timeout=30)
            response = client.post(url + "/submit", headers=headers, json={"answers": answers})
            return response, expected, round((9 + index.bit_count()) / 30 * 100, 1)

        started = monotonic()
        with ThreadPoolExecutor(max_workers=60) as pool:
            results = list(pool.map(submit, range(60)))
        print(f"60 人交卷用时 {monotonic() - started:.2f}s")
        errors = [response.json() for response, _, _ in results if response.status_code != 200]
        assert not errors, errors
        expected_scores = {}
        for response, expected, score in results:
            result = data(response)
            assert (result["status"], result["score"]) == ("graded", score)
            assert [row["student_answer"] for row in result["questions"]] == expected
            expected_scores[result["id"]] = score
        assert len(expected_scores) == 60
        report = data(client.get(f"{TEACHER}/{paper}/classes/1/results", headers=teacher))
        assert report["graded_count"] == len(report["items"]) == 60
        assert {row["id"]: row["score"] for row in report["items"] if row["status"] == "graded"} == expected_scores
        assert report["average_score"] == round(sum(expected_scores.values()) / 60, 1)
        with engine.connect() as connection:
            assert connection.scalar(select(func.count()).select_from(exam_question_responses)) == 1800
        engine.dispose()
