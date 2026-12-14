import sys
from datetime import timedelta
from pathlib import Path

from sqlalchemy import insert, select, update

from backend.app.exam_tables import exam_attempts, exam_paper_questions, exam_papers, exam_question_responses
from backend.app.knowledge_tables import knowledge_points, question_knowledge_points
from backend.app.storage import classes, database_engine, questions, users, utcnow


def seed_report_scenario(engine):
    now = utcnow()
    with engine.begin() as connection:
        accounts = dict(connection.execute(select(users.c.username, users.c.id)).all())
        teacher = accounts["teacher01"]
        colleague = connection.scalar(insert(users).values(
            username="report-colleague", name="报告测试同事", role="teacher", password_hash="unused-test-account",
        ).returning(users.c.id))
        second_class = connection.scalar(insert(classes).values(
            name="报告测试二班", teacher_id=teacher,
        ).returning(classes.c.id))
        classmates = connection.execute(insert(users).returning(users.c.id), [
            {"name": f"报告学生{index:02}", "username": f"report-student-{index}", "role": "student",
             "class_id": 1, "password_hash": "unused-test-account"} for index in range(1, 21)
        ]).scalars().all()
        paper_ids = connection.execute(insert(exam_papers).returning(exam_papers.c.id), [
            {"name": f"分页考试{index:02}", "created_by": teacher, "status": "published"} for index in range(1, 22)
        ]).scalars().all()
        outside_paper = connection.scalar(insert(exam_papers).values(
            name="同事历史考试", created_by=colleague, status="published",
        ).returning(exam_papers.c.id))
        connection.execute(insert(exam_attempts), [
            {"paper_id": paper, "student_id": accounts["student01"], "class_id": 1,
             "published_by": publisher, "published_at": now - timedelta(days=22 - index), "status": "pending"}
            for index, (paper, publisher) in enumerate(
                [(paper, teacher) for paper in paper_ids[:-1]] + [(outside_paper, colleague)], start=1)
        ])
        latest = paper_ids[-1]
        attempt_ids = connection.execute(insert(exam_attempts).returning(exam_attempts.c.id), [
            {"paper_id": latest, "student_id": student, "class_id": 1, "published_by": teacher,
             "published_at": now, "status": "graded", "score": 0, "submitted_at": now, "graded_at": now}
            for student in [accounts["student01"], accounts["student02"], *classmates]
        ]).scalars().all()
        question_ids = connection.execute(insert(questions).returning(questions.c.id), [
            {"stem": f"报告题{index:02}", "type": "fill", "options": [], "answer": "NaCl", "difficulty": 2,
             "status": "approved", "created_by": teacher, "created_at": now} for index in range(1, 22)
        ]).scalars().all()
        point_ids = connection.execute(insert(knowledge_points).returning(knowledge_points.c.id), [
            {"name": f"分页知识点{index:02}", "aliases": [], "created_by": teacher} for index in range(1, 22)
        ]).scalars().all()
        connection.execute(insert(question_knowledge_points), [
            {"question_id": question, "knowledge_point_id": point, "weight": 1.0}
            for question, point in zip(question_ids, point_ids)
        ])
        connection.execute(insert(exam_paper_questions), [
            {"paper_id": latest, "question_id": question, "position": index}
            for index, question in enumerate(question_ids, start=1)
        ])
        connection.execute(insert(exam_question_responses), [
            {"attempt_id": attempt, "question_id": question, "answer": "B", "correct": index == 0}
            for index, attempt in enumerate(attempt_ids) for question in question_ids
        ])
        connection.execute(update(users).where(users.c.id == classmates[-1]).values(class_id=second_class))
    return paper_ids, outside_paper


if __name__ == "__main__":
    engine = database_engine(Path(sys.argv[1]))
    try:
        seed_report_scenario(engine)
    finally:
        engine.dispose()
