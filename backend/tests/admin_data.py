import sys
from datetime import timedelta
from pathlib import Path

from sqlalchemy import insert, select, update

from backend.app.exam_tables import exam_attempts, exam_papers
from backend.app.practice_tables import practice_prompts, practice_responses
from backend.app.review_tables import review_responses, review_tasks
from backend.app.storage import classes, database_engine, users, utcnow


def seed_admin_scenario(engine):
    now = utcnow()
    with engine.begin() as connection:
        accounts = dict(connection.execute(select(users.c.username, users.c.id)).all())
        original_class = connection.scalar(select(classes.c.id).where(classes.c.teacher_id == accounts["teacher01"]))
        teacher = connection.scalar(insert(users).values(
            name="教师二", username="teacher02", role="teacher", password_hash="unused-test-account",
        ).returning(users.c.id))
        second_class = connection.scalar(insert(classes).values(
            name="管理员测试二班", teacher_id=teacher,
        ).returning(classes.c.id))
        empty_class = connection.scalar(insert(classes).values(
            name="管理员测试空班", teacher_id=teacher,
        ).returning(classes.c.id))
        classmates = connection.execute(insert(users).returning(users.c.id), [
            {"name": f"测试学生{index:02}", "username": f"admin-test-{index}", "role": "student",
             "class_id": original_class if index != 3 else second_class, "password_hash": "unused-test-account"}
            for index in range(1, 24)
        ]).scalars().all()
        student = accounts["student01"]
        connection.execute(update(users).where(users.c.id == student).values(class_id=second_class))
        paper = connection.scalar(insert(exam_papers).values(
            name="管理员测试周测", created_by=accounts["teacher01"], status="published",
        ).returning(exam_papers.c.id))
        draft = connection.scalar(insert(exam_papers).values(
            name="管理员测试草稿", created_by=accounts["teacher01"], status="draft",
        ).returning(exam_papers.c.id))
        connection.execute(insert(exam_attempts), [
            {"paper_id": paper, "student_id": student_id, "class_id": class_id,
             "published_by": accounts["teacher01"], "published_at": now - timedelta(days=1),
             "submitted_at": now if status in ("submitted", "graded") else None,
             "graded_at": now if status == "graded" else None, "score": score, "status": status}
            for student_id, class_id, status, score in (
                (student, original_class, "graded", 0.0),
                (accounts["student02"], original_class, "pending", None),
                (classmates[0], original_class, "in_progress", None),
                (classmates[1], original_class, "submitted", None),
                (classmates[2], second_class, "graded", 80.0),
            )
        ])
        for index in range(1, 6):
            older_paper = connection.scalar(insert(exam_papers).values(
                name=f"历史考试{index}", created_by=accounts["teacher01"], status="published",
            ).returning(exam_papers.c.id))
            date = now - timedelta(days=index + 1)
            connection.execute(insert(exam_attempts).values(
                paper_id=older_paper, student_id=student, class_id=original_class,
                published_by=accounts["teacher01"], published_at=date, submitted_at=date,
                graded_at=date, score=60 + index, status="graded",
            ))
        connection.execute(insert(practice_prompts).values(
            student_id=student, question_id=3, progress_version=0, target_level=2, difficulty=2,
        ))
        prompt_ids = connection.execute(insert(practice_prompts).returning(practice_prompts.c.id), [
            {"student_id": student, "question_id": 1, "progress_version": index,
             "target_level": 2, "difficulty": 2}
            for index in range(21)
        ]).scalars().all()
        connection.execute(insert(practice_responses), [
            {"student_id": student, "question_id": 1, "correct": index % 2 == 0,
             "answered_at": now - timedelta(days=index), "target_level": 2, "difficulty": 2, "next_level": 2,
             "prompt_id": prompt_id, "answer": "B", "correct_streak": 0}
            for index, prompt_id in enumerate(prompt_ids)
        ])
        connection.execute(insert(review_tasks), [
            {"student_id": student, "question_id": 1, "level": 1, "due_at": now, "event_at": now},
            {"student_id": student, "question_id": 2, "level": 0, "due_at": now, "event_at": now},
        ])
        connection.execute(insert(review_responses).values(
            student_id=student, question_id=1, answer="B", correct=False, answered_at=now - timedelta(days=2),
        ))
        connection.execute(update(review_responses).where(
            review_responses.c.student_id == student, review_responses.c.question_id == 1,
        ).values(correct=True, answered_at=now))
    return accounts | {"teacher02": teacher, "original_class": original_class, "second_class": second_class,
                       "empty_class": empty_class, "paper": paper, "draft": draft}


if __name__ == "__main__":
    engine = database_engine(Path(sys.argv[1]))
    try:
        seed_admin_scenario(engine)
    finally:
        engine.dispose()
