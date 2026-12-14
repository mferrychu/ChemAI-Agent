from datetime import timezone

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from starlette.exceptions import HTTPException

from .exam_tables import (
    exam_attempts as attempts,
    exam_paper_questions as paper_questions,
    exam_papers as papers,
    exam_question_references as references,
    exam_question_responses as responses,
)
from .grading import is_correct, total_score
from .questions import add_knowledge_point_names, list_questions, paginate, public_question
from .storage import classes, questions, users, utcnow


def owned(connection, table, record_id, owner_column, owner_id):
    row = connection.execute(select(table).where(table.c.id == record_id)).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "记录不存在")
    if row[owner_column] != owner_id:
        raise HTTPException(403, "无权访问此记录")
    return dict(row)


def paper_list(connection, teacher_id, page):
    question_count = select(func.count()).where(paper_questions.c.paper_id == papers.c.id).scalar_subquery()
    query = select(papers, question_count.label("question_count")).where(
        papers.c.created_by == teacher_id,
    ).order_by(papers.c.id.desc())
    return paginate(connection, query, page)


def candidate_questions(connection, user, paper_id, keyword, difficulty, page):
    if paper_id is not None:
        owned(connection, papers, paper_id, "created_by", user["id"])
    return list_questions(
        connection, user, difficulty, "approved", keyword, page, include_topics=True, candidate_paper_id=paper_id,
    )


def create_paper(connection, teacher_id, name):
    return dict(connection.execute(insert(papers).values(
        name=name, created_by=teacher_id, status="draft",
    ).returning(papers)).mappings().one())


def ordered_questions(connection, paper_id):
    query = select(questions).join(paper_questions, paper_questions.c.question_id == questions.c.id).where(
        paper_questions.c.paper_id == paper_id,
    ).order_by(paper_questions.c.position)
    return connection.execute(query).mappings().all()


def paper_detail(connection, paper_id, teacher_id):
    paper = owned(connection, papers, paper_id, "created_by", teacher_id)
    paper["questions"] = [
        public_question(row) | {"id": row["id"]} for row in ordered_questions(connection, paper_id)
    ]
    if paper["status"] == "published":
        paper["published_class_ids"] = list(connection.scalars(select(attempts.c.class_id).join(
            classes, classes.c.id == attempts.c.class_id,
        ).where(
            attempts.c.paper_id == paper_id, attempts.c.published_by == teacher_id, classes.c.teacher_id == teacher_id,
        ).distinct().order_by(attempts.c.class_id)))
    return paper


def change_paper_question(connection, paper_id, teacher_id, question_id, *, add):
    paper = owned(connection, papers, paper_id, "created_by", teacher_id)
    if paper["status"] != "draft":
        raise HTTPException(400, "已发布试卷只读")
    match = (paper_questions.c.paper_id == paper_id, paper_questions.c.question_id == question_id)
    changed = False
    if add:
        question = owned(connection, questions, question_id, "created_by", teacher_id)
        if question["status"] != "approved":
            raise HTTPException(400, "只能添加已通过的题目")
        if connection.scalar(select(paper_questions.c.question_id).where(*match)) is None:
            position = connection.scalar(select(func.max(paper_questions.c.position)).where(
                paper_questions.c.paper_id == paper_id,
            ))
            connection.execute(insert(paper_questions).values(
                paper_id=paper_id, question_id=question_id, position=(position or 0) + 1,
            ))
            connection.execute(sqlite_insert(references).values(
                paper_id=paper_id, question_id=question_id,
            ).on_conflict_do_nothing())
            changed = True
    else:
        changed = bool(connection.execute(delete(paper_questions).where(*match)).rowcount)
    if changed:
        connection.execute(update(papers).where(papers.c.id == paper_id).values(revision=papers.c.revision + 1))
    return paper_detail(connection, paper_id, teacher_id)


def replace_paper_questions(connection, paper_id, teacher_id, ids):
    current = paper_detail(connection, paper_id, teacher_id)
    if current["status"] != "draft":
        raise HTTPException(400, "已发布试卷只读")
    if [row["id"] for row in current["questions"]] != ids:
        connection.execute(delete(paper_questions).where(paper_questions.c.paper_id == paper_id))
        for question_id in ids:
            change_paper_question(connection, paper_id, teacher_id, question_id, add=True)
        if not ids:
            connection.execute(update(papers).where(papers.c.id == paper_id).values(revision=papers.c.revision + 1))


def paper_review(connection, paper_id, teacher_id):
    paper = paper_detail(connection, paper_id, teacher_id)
    paper["questions"] = add_knowledge_point_names(connection, [
        public_question(row) | {key: row[key] for key in ("id", "answer", "explanation", "difficulty")}
        for row in ordered_questions(connection, paper_id)
    ])
    return paper


def class_and_student_ids(connection, class_id, teacher_id):
    classroom = owned(connection, classes, class_id, "teacher_id", teacher_id)
    student_ids = select(users.c.id).where(users.c.role == "student", users.c.class_id == class_id)
    return classroom, student_ids


def publication_preview(connection, paper_id, class_id, teacher_id):
    owned(connection, papers, paper_id, "created_by", teacher_id)
    classroom, student_ids = class_and_student_ids(connection, class_id, teacher_id)
    already_published = select(attempts.c.student_id).where(attempts.c.paper_id == paper_id)
    count = connection.scalar(select(func.count()).select_from(
        student_ids.where(users.c.id.not_in(already_published)).subquery(),
    ))
    return {"class_name": classroom["name"], "recipient_count": count}


def publish(connection, paper_id, class_id, teacher_id):
    owned(connection, papers, paper_id, "created_by", teacher_id)
    _, student_ids = class_and_student_ids(connection, class_id, teacher_id)
    if not ordered_questions(connection, paper_id):
        raise HTTPException(400, "卷子里还没有题")
    students = connection.scalars(student_ids).all()
    if not students:
        raise HTTPException(400, "该班还没有学生")
    now = utcnow()
    result = connection.execute(sqlite_insert(attempts).on_conflict_do_nothing(
        index_elements=["paper_id", "student_id"],
    ), [
        dict(paper_id=paper_id, student_id=student_id, class_id=class_id, published_by=teacher_id,
             published_at=now, status="pending") for student_id in students
    ])
    connection.execute(update(papers).where(papers.c.id == paper_id).values(status="published"))
    return {"recipient_count": result.rowcount}


def utc_fields(row):
    return {key: value.replace(tzinfo=timezone.utc) if key.endswith("_at") and value is not None else value
            for key, value in row.items()}


def attempt_list(connection, student_id, page):
    query = select(attempts, papers.c.name).join(papers, papers.c.id == attempts.c.paper_id).where(
        attempts.c.student_id == student_id,
    ).order_by(
        attempts.c.status.in_(("pending", "in_progress")).desc(),
        attempts.c.id.desc(),
    )
    result = paginate(connection, query, page)
    result["items"] = [utc_fields(row) for row in result["items"]]
    return result


def start(connection, attempt_id, student_id):
    attempt = owned(connection, attempts, attempt_id, "student_id", student_id)
    if attempt["status"] not in ("pending", "in_progress"):
        raise HTTPException(400, "已经交过卷了")
    connection.execute(update(attempts).where(attempts.c.id == attempt_id).values(status="in_progress"))
    rows = ordered_questions(connection, attempt["paper_id"])
    return {
        "status": "in_progress",
        "question_ids": [row["id"] for row in rows],
        "questions": [public_question(row) for row in rows],
    }


def attempt_status(connection, attempt_id, student_id):
    return owned(connection, attempts, attempt_id, "student_id", student_id)["status"]


def in_progress_attempt(connection, attempt_id, student_id):
    attempt = owned(connection, attempts, attempt_id, "student_id", student_id)
    if attempt["status"] != "in_progress":
        message = "请先开始作答" if attempt["status"] == "pending" else "已经交过卷了"
        raise HTTPException(400, message)
    return attempt


def collect(connection, attempt_id, student_id, answers):
    attempt = in_progress_attempt(connection, attempt_id, student_id)
    question_ids = connection.scalars(select(paper_questions.c.question_id).where(
        paper_questions.c.paper_id == attempt["paper_id"],
    ).order_by(paper_questions.c.position)).all()
    if not answers.keys() <= set(question_ids):
        raise HTTPException(400, "答案包含卷外题目")
    connection.execute(insert(responses), [
        dict(attempt_id=attempt_id, question_id=question_id, answer=answers.get(question_id, ""))
        for question_id in question_ids
    ])
    connection.execute(update(attempts).where(attempts.c.id == attempt_id).values(
        status="submitted", submitted_at=utcnow(),
    ))


def response_rows(connection, attempt):
    query = select(questions, responses.c.answer.label("student_answer"), responses.c.correct).join(
        responses, responses.c.question_id == questions.c.id,
    ).join(paper_questions, (paper_questions.c.question_id == questions.c.id)
        & (paper_questions.c.paper_id == attempt["paper_id"])).where(
        responses.c.attempt_id == attempt["id"],
    ).order_by(paper_questions.c.position)
    return connection.execute(query).mappings().all()


def grade(connection, attempt_id, student_id, *, schedule):
    attempt = owned(connection, attempts, attempt_id, "student_id", student_id)
    if attempt["status"] != "submitted" or attempt["score"] is not None:
        raise HTTPException(400, "当前作答无法重试判分")
    rows = response_rows(connection, attempt)
    try:
        wrong_questions = [
            row["id"] for row in rows if not is_correct(row["type"], row["answer"], row["student_answer"])
        ]
        connection.execute(update(responses).where(responses.c.attempt_id == attempt_id).values(
            correct=responses.c.question_id.not_in(wrong_questions),
        ))
        correct_count = len(rows) - len(wrong_questions)
        graded_at = utcnow()
        connection.execute(update(attempts).where(attempts.c.id == attempt_id).values(
            status="graded", score=total_score(correct_count, len(rows)), graded_at=graded_at,
        ))
        schedule(connection, student_id, wrong_questions, attempt["submitted_at"], graded_at)
    except Exception as error:
        raise HTTPException(500, "答案已收，判分未完成，请重试") from error


def result_question(row):
    return public_question(row) | {
        "student_answer": row["student_answer"],
        "answer": row["answer"],
        "explanation": row["explanation"],
        "correct": row["correct"],
    }


def student_result(connection, attempt_id, student_id):
    attempt = owned(connection, attempts, attempt_id, "student_id", student_id)
    result = utc_fields(attempt)
    if attempt["status"] == "graded":
        result["questions"] = [result_question(row) for row in response_rows(connection, attempt)]
    return result


def teacher_results(connection, paper_id, class_id, teacher_id):
    owned(connection, papers, paper_id, "created_by", teacher_id)
    owned(connection, classes, class_id, "teacher_id", teacher_id)
    query = select(attempts, users.c.name.label("student_name")).join(
        users, users.c.id == attempts.c.student_id,
    ).where(attempts.c.paper_id == paper_id, attempts.c.class_id == class_id,
            attempts.c.published_by == teacher_id).order_by(attempts.c.id)
    rows = [utc_fields(row) for row in connection.execute(query).mappings()]
    for row in rows:
        if row["status"] == "graded":
            row["questions"] = [result_question(question) for question in response_rows(connection, row)]
    scores = [row["score"] for row in rows if row["status"] == "graded" and row["score"] is not None]
    return {"items": rows, "graded_count": len(scores),
            "average_score": round(sum(scores) / len(scores), 1) if scores else None}


def exam_mistakes_query(student_id):
    return select(
        questions, responses.c.answer.label("student_answer"), responses.c.correct,
        attempts.c.id.label("attempt_id"), attempts.c.paper_id, attempts.c.submitted_at,
        papers.c.name.label("paper_name"),
    ).join(responses, responses.c.question_id == questions.c.id).join(
        attempts, attempts.c.id == responses.c.attempt_id,
    ).join(papers, papers.c.id == attempts.c.paper_id).where(
        attempts.c.student_id == student_id, attempts.c.status == "graded", responses.c.correct.is_(False),
    )


def mistakes(connection, student_id, *, teacher_id=None):
    query = exam_mistakes_query(student_id)
    if teacher_id is not None:
        led_classes = select(classes.c.id).where(classes.c.teacher_id == teacher_id)
        scope = (attempts.c.class_id.in_(led_classes), attempts.c.published_by == teacher_id)
        if connection.scalar(select(attempts.c.id).where(*scope, attempts.c.student_id == student_id)) is None:
            raise HTTPException(403, "无权查看该学生的考试错题")
        query = query.where(*scope)
    latest = {}
    for row in connection.execute(query.order_by(attempts.c.submitted_at.desc(), attempts.c.id.desc())).mappings():
        if row["id"] not in latest:
            source = {key: row[key] for key in ("attempt_id", "paper_id", "paper_name", "submitted_at")}
            source["type"] = "exam"
            latest[row["id"]] = result_question(row) | {"question_id": row["id"], "source": utc_fields(source)}
    return list(latest.values())
