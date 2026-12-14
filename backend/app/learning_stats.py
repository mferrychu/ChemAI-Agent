from sqlalchemy import Integer, cast, func, select

from .exam_tables import exam_attempts, exam_question_responses
from .knowledge_tables import knowledge_points, question_knowledge_points
from .practice_tables import practice_responses


def exam_answers(attempt_scope):
    return select(
        exam_question_responses.c.question_id, exam_question_responses.c.correct,
    ).join(exam_attempts, exam_attempts.c.id == exam_question_responses.c.attempt_id).where(
        exam_attempts.c.status == "graded", *attempt_scope,
    )


def personal_answers(student_id):
    return exam_answers((exam_attempts.c.student_id == student_id,)).union_all(
        select(practice_responses.c.question_id, practice_responses.c.correct)
        .where(practice_responses.c.student_id == student_id),
    )


def point_statistics(observations):
    answers = observations.subquery()
    attempts = func.count()
    wrong = func.sum(cast(answers.c.correct.is_(False), Integer))
    error_rate = wrong * 1.0 / attempts
    return select(
        knowledge_points.c.id, knowledge_points.c.name, attempts.label("attempt_count"),
        wrong.label("wrong_count"), error_rate.label("error_rate"),
    ).select_from(answers.join(
        question_knowledge_points, question_knowledge_points.c.question_id == answers.c.question_id,
    ).join(
        knowledge_points, knowledge_points.c.id == question_knowledge_points.c.knowledge_point_id,
    )).group_by(knowledge_points.c.id, knowledge_points.c.name)


def weak_points(connection, observations):
    statistics = point_statistics(observations).subquery()
    rows = connection.execute(select(statistics).where(
        statistics.c.attempt_count >= 2, statistics.c.wrong_count > 0,
    ).order_by(statistics.c.error_rate.desc(), statistics.c.attempt_count.desc(), statistics.c.id).limit(3))
    return [dict(row) for row in rows.mappings()]
