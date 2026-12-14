from pydantic import BaseModel, Field
from sqlalchemy import func, insert, select
from starlette.exceptions import HTTPException

from . import exams, learning_stats, review
from .grading import is_correct
from .knowledge_tables import question_knowledge_points
from .practice_tables import practice_prompts as prompts, practice_responses as responses
from .questions import public_question
from .storage import questions


class PracticeInput(BaseModel):
    question_ids: list[int] | None = Field(default=None, max_length=100)
    recommended: bool = False


def progress(connection, student_id):
    row = connection.execute(select(
        responses.c.id, responses.c.next_level, responses.c.correct_streak,
    ).where(responses.c.student_id == student_id).order_by(responses.c.id.desc()).limit(1)).one_or_none()
    return tuple(row) if row else (0, 2, 0)


def adaptive_question(connection, candidates, student_id, level):
    weak = learning_stats.weak_points(connection, learning_stats.personal_answers(student_id))
    recent = recent_questions(connection, student_id)
    if not weak:
        return pick_question(connection, candidates.where(questions.c.difficulty == 2), recent, 2), True
    weak_ids = [point["id"] for point in weak]
    candidates = candidates.where(questions.c.id.in_(select(question_knowledge_points.c.question_id).where(
        question_knowledge_points.c.knowledge_point_id.in_(weak_ids),
    )))
    return pick_question(connection, candidates, recent, level), False


def recent_questions(connection, student_id):
    return list(connection.scalars(select(responses.c.question_id).where(
        responses.c.student_id == student_id,
    ).order_by(responses.c.id.desc()).limit(20)))


def pick_question(connection, candidates, recent, level):
    for size in (20, 10, 5, 0):
        row = connection.execute(candidates.where(questions.c.id.not_in(recent[:size])).order_by(
            (questions.c.difficulty == level).desc(), func.random(),
        ).limit(1)).mappings().one_or_none()
        if row is not None:
            return row
    return None


def eligible_questions(student_id):
    return select(questions).where(
        questions.c.status == "approved", questions.c.id.not_in(review.protected_questions(student_id)),
    )


def recent_wrong_practice(connection, student_id):
    recent = connection.execute(select(
        responses.c.id, responses.c.question_id, responses.c.difficulty, responses.c.correct,
    ).where(responses.c.student_id == student_id).order_by(responses.c.id.desc()).limit(3)).all()
    if len(recent) == 3 and all(not row.correct for row in recent):
        return recent[0]
    return None


def sharing_knowledge_points(points):
    return questions.c.id.in_(select(question_knowledge_points.c.question_id).where(
        question_knowledge_points.c.knowledge_point_id.in_(points),
    ))


def similar_question(connection, student_id, question_id):
    points = select(question_knowledge_points.c.knowledge_point_id).where(
        question_knowledge_points.c.question_id == question_id,
    )
    difficulty = connection.scalar(select(questions.c.difficulty).where(questions.c.id == question_id))
    candidates = eligible_questions(student_id).where(
        questions.c.id != question_id, sharing_knowledge_points(points),
    )
    return pick_question(connection, candidates, recent_questions(connection, student_id), difficulty)


def easier_question(connection, student_id, wrong):
    if wrong.difficulty == 1:
        return None, False
    candidates = eligible_questions(student_id).where(questions.c.difficulty < wrong.difficulty)
    points = select(question_knowledge_points.c.knowledge_point_id).where(
        question_knowledge_points.c.question_id == wrong.question_id,
    )
    recent = recent_questions(connection, student_id)
    level = wrong.difficulty - 1
    row = pick_question(connection, candidates.where(sharing_knowledge_points(points)), recent, level)
    if row is not None:
        return row["id"], True
    row = pick_question(connection, candidates, recent, level)
    return (row["id"] if row is not None else None), False


def issue(connection, student_id, question_ids, *, recommended=False):
    version, level, _ = progress(connection, student_id)
    candidates = eligible_questions(student_id)
    index = None
    cold_start = False
    if question_ids is None:
        row, cold_start = adaptive_question(connection, candidates, student_id, level)
    else:
        by_id = {row["id"]: row for row in connection.execute(
            candidates.where(questions.c.id.in_(question_ids)),
        ).mappings()}
        index, row = next(((index, by_id[qid]) for index, qid in enumerate(question_ids) if qid in by_id), (None, None))
    if row is None:
        result = {"question": None, "target_level": level, "cold_start": cold_start}
        if recommended and question_ids and len(question_ids) == 1:
            result["unavailable_reason"] = (
                "这道题在你正在作答的试卷中，结束考试后可继续练习。"
                if review.question_is_protected(connection, student_id, question_ids[0])
                else "这道题已不在可练习的题库中。"
            )
        return result
    prompt_id = connection.scalar(insert(prompts).values(
        student_id=student_id, question_id=row["id"], progress_version=version,
        target_level=level, difficulty=row["difficulty"],
    ).returning(prompts.c.id))
    return {
        "id": prompt_id, "target_level": level, "question": public_question(row),
        "cold_start": cold_start, "index": index,
    }


def accessible_prompt(connection, student_id, prompt_id):
    prompt = exams.owned(connection, prompts, prompt_id, "student_id", student_id)
    question_id = prompt["question_id"]
    review.ensure_question_available(connection, student_id, question_id)
    question = connection.execute(select(questions).where(
        questions.c.id == question_id, questions.c.status == "approved",
    )).mappings().one_or_none()
    if question is None:
        raise HTTPException(404, "这道题已不可用，请取下一题")
    previous = connection.execute(select(responses).where(responses.c.prompt_id == prompt_id)).mappings().one_or_none()
    return prompt, question, previous


def feedback(question, response):
    return exams.result_question(dict(question) | {"student_answer": response["answer"], "correct": response["correct"]}) | {
        "target_level": response["target_level"], "difficulty": response["difficulty"],
        "next_level": response["next_level"],
    }


def result(connection, student_id, prompt_id):
    _, question, previous = accessible_prompt(connection, student_id, prompt_id)
    if previous is None:
        raise HTTPException(404, "尚未作答")
    return feedback(question, previous)


def submit(connection, student_id, prompt_id, answer, now):
    prompt, question, previous = accessible_prompt(connection, student_id, prompt_id)
    if previous is not None:
        return feedback(question, previous)
    version, level, streak = progress(connection, student_id)
    if prompt["progress_version"] != version:
        raise HTTPException(409, "练习进度已更新，请取下一题")
    correct = is_correct(question["type"], question["answer"], answer)
    if not correct:
        next_level, streak = max(1, level - 1), 0
    elif streak == 1:
        next_level, streak = min(3, level + 1), 0
    else:
        next_level, streak = level, 1
    values = dict(
        prompt_id=prompt_id, student_id=student_id, question_id=question["id"], answer=answer,
        correct=correct, answered_at=now, target_level=level, difficulty=prompt["difficulty"],
        next_level=next_level, correct_streak=streak,
    )
    connection.execute(insert(responses).values(**values))
    return feedback(question, values)
