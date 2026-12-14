from sqlalchemy import and_, case, func, or_, select
from starlette.exceptions import HTTPException

from .exams import utc_fields
from .exam_tables import exam_attempts as attempts, exam_papers as papers
from .practice_tables import practice_responses
from .questions import paginate
from .review_tables import review_responses, review_tasks
from .storage import classes, users


def paged_times(connection, query, page):
    result = paginate(connection, query, page)
    result["items"] = [utc_fields(row) for row in result["items"]]
    return result


def classroom(connection, class_id):
    row = connection.execute(select(
        classes.c.id, classes.c.name, classes.c.teacher_id, users.c.name.label("teacher_name"),
    ).outerjoin(users, users.c.id == classes.c.teacher_id).where(classes.c.id == class_id)).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "班级不存在")
    return dict(row)


def class_students(connection, class_id, page):
    info = classroom(connection, class_id)
    query = select(users.c.id, users.c.name, users.c.username).where(
        users.c.role == "student", users.c.class_id == class_id,
    ).order_by(users.c.id)
    return {"classroom": info, **paginate(connection, query, page)}


def people(connection, name, role, class_id, page):
    teaching = classes.alias("teaching")
    query = select(
        users.c.id, users.c.name, users.c.username, users.c.role, users.c.class_id,
        classes.c.name.label("class_name"),
        select(func.group_concat(teaching.c.name, "、")).where(teaching.c.teacher_id == users.c.id)
        .correlate(users).scalar_subquery().label("teaching_classes"),
    ).outerjoin(classes, classes.c.id == users.c.class_id).order_by(users.c.id)
    if name and name.strip():
        query = query.where(users.c.name.contains(name.strip(), autoescape=True))
    if role:
        query = query.where(users.c.role == role)
    if class_id is not None:
        classroom(connection, class_id)
        teaching_this_class = select(classes.c.id).where(
            classes.c.id == class_id, classes.c.teacher_id == users.c.id,
        ).correlate(users).exists()
        query = query.where(or_(users.c.class_id == class_id, and_(users.c.role == "teacher", teaching_this_class)))
    return paginate(connection, query, page)


def class_exams(connection, class_id, page):
    classroom(connection, class_id)
    published_at = func.max(attempts.c.published_at)
    query = select(
        papers.c.id, papers.c.name, attempts.c.published_by, users.c.name.label("publisher_name"),
        published_at.label("published_at"),
    ).join(attempts, attempts.c.paper_id == papers.c.id).outerjoin(
        users, users.c.id == attempts.c.published_by,
    ).where(attempts.c.class_id == class_id, papers.c.status == "published").group_by(
        papers.c.id, papers.c.name, attempts.c.published_by, users.c.name,
    ).order_by(published_at.desc(), papers.c.id.desc(), attempts.c.published_by)
    return paged_times(connection, query, page)


def exam_results(connection, class_id, paper_id, page):
    scope = (attempts.c.class_id == class_id, attempts.c.paper_id == paper_id, papers.c.status == "published")
    classroom(connection, class_id)
    query = select(
        attempts.c.id, attempts.c.student_id, users.c.name.label("student_name"), attempts.c.status,
        case((attempts.c.status == "graded", attempts.c.score)).label("score"),
        attempts.c.submitted_at, attempts.c.graded_at,
    ).join(papers, papers.c.id == attempts.c.paper_id).outerjoin(
        users, users.c.id == attempts.c.student_id,
    ).where(*scope).order_by(attempts.c.id)
    result = paged_times(connection, query, page)
    if not result["total"]:
        raise HTTPException(404, "该班没有这次已发布考试")
    return result


def student(connection, student_id):
    row = connection.execute(select(
        users.c.id, users.c.name, users.c.username, users.c.class_id, classes.c.name.label("class_name"),
    ).outerjoin(classes, classes.c.id == users.c.class_id).where(
        users.c.id == student_id, users.c.role == "student",
    )).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "学生不存在")
    return dict(row)


def practices(connection, student_id, page):
    student(connection, student_id)
    query = select(
        practice_responses.c.id, practice_responses.c.question_id, practice_responses.c.answered_at,
        practice_responses.c.correct, practice_responses.c.difficulty,
        practice_responses.c.target_level, practice_responses.c.next_level,
    ).where(practice_responses.c.student_id == student_id).order_by(
        practice_responses.c.answered_at.desc(), practice_responses.c.id.desc(),
    )
    return paged_times(connection, query, page)


def reviews(connection, student_id, page):
    student(connection, student_id)
    question_ids = select(review_tasks.c.question_id).where(review_tasks.c.student_id == student_id).union(
        select(review_responses.c.question_id).where(review_responses.c.student_id == student_id),
    ).subquery()
    query = select(
        question_ids.c.question_id, review_tasks.c.level, review_tasks.c.due_at,
        review_responses.c.answered_at, review_responses.c.correct,
    ).outerjoin(review_tasks, and_(
        review_tasks.c.student_id == student_id, review_tasks.c.question_id == question_ids.c.question_id,
    )).outerjoin(review_responses, and_(
        review_responses.c.student_id == student_id, review_responses.c.question_id == question_ids.c.question_id,
    )).order_by(question_ids.c.question_id)
    return paged_times(connection, query, page)
