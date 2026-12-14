from sqlalchemy import Integer, and_, case, cast, distinct, func, select
from starlette.exceptions import HTTPException

from . import exams, learning_stats, review
from .exam_tables import exam_attempts as attempts, exam_paper_questions as paper_questions
from .exam_tables import exam_papers as papers, exam_question_responses as responses
from .questions import paginate
from .review_tables import review_responses
from .storage import questions, users


def recent_scores(connection, scope):
    newest = select(
        attempts.c.id, attempts.c.paper_id, attempts.c.score, attempts.c.graded_at, papers.c.name,
    ).join(papers, papers.c.id == attempts.c.paper_id).where(
        *scope, attempts.c.status == "graded", attempts.c.score.is_not(None),
    ).order_by(attempts.c.graded_at.desc(), attempts.c.id.desc()).limit(5).subquery()
    return [exams.utc_fields(row) for row in connection.execute(
        select(newest).order_by(newest.c.graded_at, newest.c.id),
    ).mappings()]


def knowledge_summary(connection, observations):
    points = learning_stats.point_statistics(observations).subquery()
    mastery = connection.scalar(select(func.avg(1 - points.c.error_rate)).where(points.c.attempt_count >= 2))
    return {
        "weak_points": learning_stats.weak_points(connection, observations),
        "mastery": round(mastery * 100, 1) if mastery is not None else 0,
        "has_mastery": mastery is not None,
    }


def student_report(connection, student_id, now):
    observations = learning_stats.personal_answers(student_id)
    scores = recent_scores(connection, (attempts.c.student_id == student_id,))
    due_count = connection.scalar(select(func.count()).select_from(review.due_tasks(student_id, now).subquery()))
    has_answers = connection.scalar(observations.exists().select())
    has_ungraded_submission = connection.scalar(select(attempts.c.id).where(
        attempts.c.student_id == student_id, attempts.c.status == "submitted",
    ).exists().select())
    has_review = connection.scalar(select(review_responses.c.student_id).where(
        review_responses.c.student_id == student_id,
    ).exists().select())
    return {
        "scores": scores, "due_count": due_count,
        **knowledge_summary(connection, observations),
        "has_records": bool(scores or due_count or has_answers or has_ungraded_submission or has_review),
    }


def authorized_attempts(teacher_id, class_id):
    return (
        attempts.c.class_id == class_id,
        attempts.c.published_by == teacher_id,
    )


def exam_summary(connection, authorized, paper_id, participants_page, questions_page):
    scope = (*authorized, attempts.c.paper_id == paper_id)
    counts = dict(connection.execute(select(attempts.c.status, func.count()).where(
        *scope,
    ).group_by(attempts.c.status)).all())
    correct = func.sum(cast(responses.c.correct.is_(True), Integer))
    graded = func.count(responses.c.question_id)
    question_query = (
        select(
            questions.c.id, questions.c.stem, paper_questions.c.position,
            graded.label("graded_count"), (correct * 1.0 / func.nullif(graded, 0)).label("correct_rate"),
        ).select_from(paper_questions.join(questions, questions.c.id == paper_questions.c.question_id))
        .outerjoin(attempts, and_(*scope, attempts.c.status == "graded"))
        .outerjoin(responses, (responses.c.attempt_id == attempts.c.id)
                   & (responses.c.question_id == paper_questions.c.question_id))
        .where(paper_questions.c.paper_id == paper_id)
        .group_by(questions.c.id, questions.c.stem, paper_questions.c.position)
        .order_by(paper_questions.c.position, questions.c.id)
    )
    graded_answers = select(responses.c.question_id).join(
        attempts, attempts.c.id == responses.c.attempt_id,
    ).join(paper_questions, and_(
        paper_questions.c.paper_id == attempts.c.paper_id, paper_questions.c.question_id == responses.c.question_id,
    )).where(*scope, attempts.c.status == "graded")
    participants = select(users.c.id, users.c.name, attempts.c.status).join(
        attempts, attempts.c.student_id == users.c.id,
    ).where(*scope).order_by(users.c.id)
    return {
        "participants": paginate(connection, participants, participants_page),
        "submitted": counts.get("submitted", 0) + counts.get("graded", 0),
        "in_progress": counts.get("in_progress", 0), "pending": counts.get("pending", 0),
        "questions": paginate(connection, question_query, questions_page),
        "has_graded": connection.scalar(graded_answers.exists().select()),
    }


def student_summaries(scope, class_id):
    latest = select(
        attempts.c.student_id, attempts.c.score,
        func.row_number().over(partition_by=attempts.c.student_id,
                              order_by=(attempts.c.graded_at.desc(), attempts.c.id.desc())).label("rank"),
    ).where(*scope, attempts.c.status == "graded", attempts.c.score.is_not(None)).subquery()
    mistakes = select(
        attempts.c.student_id, func.count(distinct(responses.c.question_id)).label("wrong_count"),
    ).join(responses, responses.c.attempt_id == attempts.c.id).where(
        *scope, attempts.c.status == "graded", responses.c.correct.is_(False),
    ).group_by(attempts.c.student_id).subquery()
    current = users.c.class_id == class_id
    history = select(attempts.c.student_id).where(*scope)
    return select(
        users.c.id, users.c.name, case((current, True), else_=False).label("can_drill_down"), latest.c.score,
        func.coalesce(mistakes.c.wrong_count, 0).label("wrong_count"),
    ).outerjoin(latest, (latest.c.student_id == users.c.id) & (latest.c.rank == 1)).outerjoin(
        mistakes, mistakes.c.student_id == users.c.id,
    ).where(users.c.role == "student", current | users.c.id.in_(history)).order_by(users.c.id)


def published_exams(scope):
    published_at = func.max(attempts.c.published_at)
    return select(
        papers.c.id, papers.c.name, published_at.label("published_at"),
    ).join(attempts, attempts.c.paper_id == papers.c.id).where(*scope).group_by(
        papers.c.id, papers.c.name,
    ).order_by(published_at.desc(), papers.c.id.desc())


def knowledge_distribution(scope):
    statistics = learning_stats.point_statistics(learning_stats.exam_answers(scope)).subquery()
    return select(statistics).order_by(
        statistics.c.error_rate.desc(), statistics.c.attempt_count.desc(), statistics.c.id,
    )


def classroom_overview(connection, teacher_id, class_id):
    classroom, _ = exams.class_and_student_ids(connection, class_id, teacher_id)
    scope = authorized_attempts(teacher_id, class_id)
    exam_count = connection.scalar(select(func.count(distinct(attempts.c.paper_id))).where(*scope))
    points = connection.execute(knowledge_distribution(scope).limit(5)).mappings()
    return {"class_name": classroom["name"], "exam_count": exam_count, "knowledge_points": [dict(row) for row in points]}


def classroom_report(connection, teacher_id, class_id, paper_id, *, view, exams_page, participants_page,
                     questions_page, points_page, students_page):
    classroom, _ = exams.class_and_student_ids(connection, class_id, teacher_id)
    scope = authorized_attempts(teacher_id, class_id)
    exam_query = published_exams(scope)
    selected_query = exam_query if paper_id is None else exam_query.where(papers.c.id == paper_id)
    selected = connection.execute(selected_query.limit(1)).mappings().one_or_none()
    if paper_id is not None and selected is None:
        raise HTTPException(403, "无权查看该班的这次考试")
    options = paginate(connection, exam_query, exams_page)
    options["items"] = [exams.utc_fields(row) for row in options["items"]]
    report = {
        "class_name": classroom["name"], "exams": options, "exam_count": options["total"],
        "selected_exam": selected["id"] if selected else None,
        "selected_exam_name": selected["name"] if selected else None,
    }
    if view == "knowledge":
        report["knowledge_points"] = paginate(connection, knowledge_distribution(scope), points_page)
        report["students"] = paginate(connection, student_summaries(scope, class_id), students_page)
    else:
        report["exam"] = exam_summary(
            connection, scope, selected["id"], participants_page, questions_page,
        ) if selected else None
    return report


def teacher_student_report(connection, teacher_id, class_id, student_id, now):
    classroom, student_ids = exams.class_and_student_ids(connection, class_id, teacher_id)
    student = connection.execute(select(users.c.id, users.c.name).where(
        users.c.id == student_id, users.c.id.in_(student_ids),
    )).mappings().one_or_none()
    if student is None:
        raise HTTPException(403, "只能查看当前班级学生的学情")
    scope = (*authorized_attempts(teacher_id, class_id), attempts.c.student_id == student_id)
    observations = learning_stats.exam_answers(scope)
    wrong_questions = observations.with_only_columns(responses.c.question_id).where(responses.c.correct.is_(False))
    due = review.due_tasks(student_id, now).where(review.tasks.c.question_id.in_(wrong_questions))
    return {
        "student_name": student["name"], "class_name": classroom["name"], "scores": recent_scores(connection, scope),
        **knowledge_summary(connection, observations),
        "due_count": connection.scalar(select(func.count()).select_from(due.subquery())),
    }
