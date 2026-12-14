from datetime import datetime, time, timedelta, timezone

from sqlalchemy import func, literal, select, union_all
from sqlalchemy.dialects.sqlite import insert
from starlette.exceptions import HTTPException

from . import exams
from .exam_tables import exam_attempts, exam_paper_questions, exam_papers, exam_question_responses
from .grading import is_correct
from .practice_tables import practice_responses
from .questions import paginate, public_question
from .review_tables import review_responses, review_tasks
from .storage import questions

INTERVALS = (1, 3, 7, 14, 30)
tasks = review_tasks
responses = review_responses


def schedule_exam_mistakes(connection, student_id, question_ids, submitted_at, graded_at):
    if not question_ids:
        return
    statement = insert(tasks)
    upsert = statement.on_conflict_do_update(
        index_elements=[tasks.c.student_id, tasks.c.question_id],
        set_={"level": 0, "event_at": statement.excluded.event_at, "due_at": statement.excluded.due_at},
        where=tasks.c.event_at < statement.excluded.event_at,
    )
    due_at = graded_at + timedelta(days=INTERVALS[0])
    connection.execute(upsert, [
        dict(student_id=student_id, question_id=question_id, level=0, event_at=submitted_at, due_at=due_at)
        for question_id in question_ids
    ])


def grade_exam(connection, attempt_id, student_id):
    return exams.grade(connection, attempt_id, student_id, schedule=schedule_exam_mistakes)


def protected_questions(student_id):
    return select(exam_paper_questions.c.question_id).join(
        exam_attempts, exam_attempts.c.paper_id == exam_paper_questions.c.paper_id,
    ).where(exam_attempts.c.student_id == student_id, exam_attempts.c.status == "in_progress")


def question_is_protected(connection, student_id, question_id):
    protected = protected_questions(student_id).where(exam_paper_questions.c.question_id == question_id)
    return bool(connection.scalar(protected.exists().select()))


def ensure_question_available(connection, student_id, question_id):
    if question_is_protected(connection, student_id, question_id):
        raise HTTPException(403, "该题正在考试中，结束考试后可继续学习")


def due_tasks(student_id, now):
    tomorrow = now.astimezone().date() + timedelta(days=1)
    cutoff = datetime.combine(tomorrow, time.min).astimezone(timezone.utc)
    return select(tasks).where(
        tasks.c.student_id == student_id, tasks.c.due_at < cutoff,
        tasks.c.question_id.not_in(protected_questions(student_id)),
    )


def due_list(connection, student_id, now, page):
    result = paginate(connection, due_tasks(student_id, now).join(questions, questions.c.id == tasks.c.question_id)
                      .add_columns(questions.c.stem).order_by(tasks.c.due_at, tasks.c.question_id), page)
    result["items"] = [exams.utc_fields(row) for row in result["items"]]
    return result


def exam_wrong_answers(student_id, question_id):
    return select(exam_question_responses.c.answer, exam_attempts.c.submitted_at).join(
        exam_attempts, exam_attempts.c.id == exam_question_responses.c.attempt_id,
    ).where(
        exam_attempts.c.student_id == student_id, exam_attempts.c.status == "graded",
        exam_question_responses.c.question_id == question_id, exam_question_responses.c.correct.is_(False),
    ).order_by(exam_attempts.c.submitted_at.desc(), exam_attempts.c.id.desc()).limit(1)


def practice_wrong_answers(student_id):
    return select(practice_responses).where(
        practice_responses.c.student_id == student_id, practice_responses.c.correct.is_(False),
    )


def review_context(connection, student_id, question_id):
    ensure_question_available(connection, student_id, question_id)
    task = connection.execute(select(tasks).where(
        tasks.c.student_id == student_id, tasks.c.question_id == question_id,
    )).mappings().one_or_none()
    previous = connection.execute(select(responses).where(
        responses.c.student_id == student_id, responses.c.question_id == question_id,
    )).mappings().one_or_none()
    exam_wrong = connection.execute(exam_wrong_answers(student_id, question_id)).one_or_none()
    practice_wrong = connection.execute(practice_wrong_answers(student_id).where(
        practice_responses.c.question_id == question_id,
    ).order_by(practice_responses.c.answered_at.desc(), practice_responses.c.id.desc()).limit(1)).mappings().one_or_none()
    last_wrong_answer = exam_wrong.answer if exam_wrong is not None else None
    if practice_wrong is not None and (exam_wrong is None or practice_wrong["answered_at"] >= exam_wrong.submitted_at):
        last_wrong_answer = practice_wrong["answer"]
    if task is None and last_wrong_answer is None and (previous is None or previous["wrong_at"] is None):
        raise HTTPException(403, "只能重做自己的复习任务或错题")
    question = connection.execute(select(questions).where(questions.c.id == question_id)).mappings().one()
    return question, task, previous, last_wrong_answer


def get_question(connection, student_id, question_id):
    question, *_ = review_context(connection, student_id, question_id)
    return public_question(question)


def submit(connection, student_id, question_id, answer, now):
    question, task, previous, last_wrong_answer = review_context(connection, student_id, question_id)
    correct = is_correct(question["type"], question["answer"], answer)
    values = {"answer": answer, "correct": correct, "answered_at": now}
    if not correct:
        values.update(wrong_answer=answer, wrong_at=now)
    connection.execute(insert(responses).values(student_id=student_id, question_id=question_id, **values)
                       .on_conflict_do_update(index_elements=[responses.c.student_id, responses.c.question_id], set_=values))
    level = task["level"] if task else None
    due_at = task["due_at"] if task else None
    if task and level < 5:
        level = level + 1 if correct else 0
        due_at = now + timedelta(days=INTERVALS[level]) if level < 5 else None
        connection.execute(tasks.update().where(
            tasks.c.student_id == student_id, tasks.c.question_id == question_id,
        ).values(level=level, due_at=due_at, event_at=now))
    return exams.result_question(dict(question) | {"student_answer": answer, "correct": correct}) | {
        "previous_answer": previous["answer"] if previous else last_wrong_answer,
        "level": level, "due_at": exams.utc_fields({"due_at": due_at})["due_at"],
    }


def mistake_events(student_id, source):
    events = []
    if source in (None, "exam"):
        events.append(exams.exam_mistakes_query(student_id).with_only_columns(
            exam_question_responses.c.question_id,
            exam_question_responses.c.answer.label("student_answer"),
            exam_attempts.c.submitted_at,
            literal("exam").label("source_type"), literal(0).label("source_order"),
            exam_attempts.c.id.label("sequence"), exam_attempts.c.id.label("attempt_id"),
            exam_attempts.c.paper_id, exam_papers.c.name.label("paper_name"),
            maintain_column_froms=True,
        ))
    if source in (None, "review"):
        events.append(select(
            responses.c.question_id, responses.c.wrong_answer.label("student_answer"),
            responses.c.wrong_at.label("submitted_at"),
            literal("review").label("source_type"), literal(1).label("source_order"),
            literal(0).label("sequence"), literal(None).label("attempt_id"),
            literal(None).label("paper_id"), literal(None).label("paper_name"),
        ).where(responses.c.student_id == student_id, responses.c.wrong_at.is_not(None)))
    if source in (None, "practice"):
        events.append(practice_wrong_answers(student_id).with_only_columns(
            practice_responses.c.question_id, practice_responses.c.answer.label("student_answer"),
            practice_responses.c.answered_at.label("submitted_at"),
            literal("practice").label("source_type"), literal(2).label("source_order"),
            practice_responses.c.id.label("sequence"), literal(None).label("attempt_id"),
            literal(None).label("paper_id"), literal(None).label("paper_name"),
        ))
    return (events[0] if len(events) == 1 else union_all(*events)).subquery()


def mistake_item(row):
    source = {"type": row["source_type"], "submitted_at": row["submitted_at"]}
    if row["source_type"] == "exam":
        source.update({key: row[key] for key in ("attempt_id", "paper_id", "paper_name")})
    return exams.result_question(dict(row) | {"correct": False}) | {
        "question_id": row["id"], "source": exams.utc_fields(source),
    }


def mistakes(connection, student_id, source=None, queued=False, page=None):
    events = mistake_events(student_id, source)
    ranked = select(events, func.row_number().over(
        partition_by=events.c.question_id,
        order_by=(events.c.submitted_at.desc(), events.c.source_order, events.c.sequence.desc()),
    ).label("rank")).where(events.c.question_id.not_in(protected_questions(student_id)))
    if queued:
        ranked = ranked.where(events.c.question_id.in_(select(tasks.c.question_id).where(
            tasks.c.student_id == student_id, tasks.c.level < 5,
        )))
    ranked = ranked.subquery()
    query = select(
        questions, ranked.c.student_answer, ranked.c.submitted_at, ranked.c.source_type,
        ranked.c.attempt_id, ranked.c.paper_id, ranked.c.paper_name,
    ).join(ranked, ranked.c.question_id == questions.c.id).where(ranked.c.rank == 1).order_by(
        ranked.c.submitted_at.desc(), questions.c.id.desc(),
    )
    if page is None:
        return [mistake_item(row) for row in connection.execute(query).mappings()]
    result = paginate(connection, query, page)
    result["items"] = [mistake_item(row) for row in result["items"]]
    return result


def question_learning_reference(connection, question_id):
    for table, reason in (
        (review_tasks, "已有复习任务"), (review_responses, "已有复习记录"), (practice_responses, "已有练习记录"),
    ):
        if connection.scalar(select(table.c.question_id).where(table.c.question_id == question_id).limit(1)) is not None:
            return f"这道题{reason}，不能删除"
    return None


def add_task(connection, student_id, question_id, now):
    ensure_question_available(connection, student_id, question_id)
    if connection.scalar(select(questions.c.id).where(
        questions.c.id == question_id, questions.c.status == "approved",
    )) is None:
        raise HTTPException(404, "这道题当前不可加入复习")

    tomorrow = now.astimezone().date() + timedelta(days=1)
    due = datetime.combine(tomorrow, time.min).astimezone(timezone.utc)
    scope = (tasks.c.student_id == student_id, tasks.c.question_id == question_id)
    previous = connection.execute(select(tasks).where(*scope)).mappings().one_or_none()
    level = 0
    if previous is None:
        connection.execute(insert(tasks).values(
            student_id=student_id, question_id=question_id, due_at=due, level=level, event_at=now,
        ))
    elif previous["level"] == 5:
        connection.execute(tasks.update().where(*scope).values(level=level, due_at=due, event_at=now))
    else:
        level = previous["level"]
        current_due = previous["due_at"].replace(tzinfo=timezone.utc)
        if current_due.astimezone().date() > tomorrow:
            connection.execute(tasks.update().where(*scope).values(due_at=due, event_at=now))
        else:
            due = current_due
    return {"question_id": question_id, "level": level, "due_date": due.astimezone().date().isoformat()}
