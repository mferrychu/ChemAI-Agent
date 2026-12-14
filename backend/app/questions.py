import re
from typing import Annotated, Literal

from pydantic import BaseModel, Field, model_validator
from sqlalchemy import delete, func, insert, select, update
from starlette.exceptions import HTTPException

from .exam_tables import exam_paper_questions, exam_question_references
from .knowledge_tables import knowledge_points, question_knowledge_points
from .storage import questions, utcnow


class QuestionInput(BaseModel):
    stem: str
    type: Literal["single", "multiple", "fill"]
    options: list[str] = Field(default_factory=list, max_length=26)
    answer: str
    explanation: str | None = None
    difficulty: Annotated[int, Field(strict=True, ge=1, le=3)]

    @model_validator(mode="after")
    def validate_answer(self):
        if not self.stem.strip() or not self.answer.strip():
            raise ValueError("请填写题干和标准答案")
        if self.type == "fill":
            if self.options:
                raise ValueError("填空题不能包含选项")
            return self
        if len(self.options) < 2 or any(not option.strip() for option in self.options):
            raise ValueError("选择题至少需要两个非空选项")
        answer = self.answer.strip().upper()
        if self.type == "single" and len(answer) != 1:
            raise ValueError("单选题只能填写一个选项字母")
        answer = re.sub(r"[\s,，、;；]+", "", answer)
        valid = {chr(ord("A") + index) for index in range(len(self.options))}
        if not answer or not set(answer) <= valid:
            raise ValueError("标准答案必须对应已有选项")
        self.answer = "".join(sorted(set(answer)))
        return self


def serialize(row):
    question = dict(row)
    question["created_at"] = question["created_at"].replace(tzinfo=utcnow().tzinfo)
    return question


class ReviewInput(BaseModel):
    status: Literal["pending", "approved"]


def paginate(connection, query, page):
    total = connection.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
    items = connection.execute(query.limit(20).offset((page - 1) * 20)).mappings().all()
    return {"items": [dict(row) for row in items], "total": total}


def public_question(row):
    return {key: row[key] for key in ("stem", "type", "options")}


def search_questions(connection, keyword, page, excluded_ids):
    query = select(questions.c.stem, questions.c.type, questions.c.options).where(
        questions.c.status == "approved", questions.c.stem.contains(keyword.strip(), autoescape=True),
        questions.c.id.not_in(excluded_ids),
    ).order_by(questions.c.id)
    return paginate(connection, query, page)


def matching_topic_questions(connection, keyword):
    points = connection.execute(select(knowledge_points)).mappings().all()
    matches = {row["id"] for row in points
               if any(keyword in label for label in (row["name"], *(row["aliases"] or [])))}
    matches.update(row["id"] for row in points if row["parent_id"] in matches)
    return select(question_knowledge_points.c.question_id).where(question_knowledge_points.c.knowledge_point_id.in_(matches))


def add_knowledge_point_names(connection, rows):
    if not rows:
        return rows
    by_id = {row["id"]: row for row in rows}
    links = question_knowledge_points
    for row in by_id.values():
        row["knowledge_points"] = []
    names = select(links.c.question_id, knowledge_points.c.name).join(
        knowledge_points, links.c.knowledge_point_id == knowledge_points.c.id,
    ).where(links.c.question_id.in_(by_id)).order_by(knowledge_points.c.id)
    for question_id, name in connection.execute(names):
        by_id[question_id]["knowledge_points"].append(name)
    return rows


def list_questions(connection, user, difficulty=None, status=None, keyword="", page=None, *, include_topics=False,
                   candidate_paper_id=None):
    query = select(questions)
    if candidate_paper_id is not None:
        in_paper = select(exam_paper_questions.c.question_id).where(exam_paper_questions.c.paper_id == candidate_paper_id)
        query = query.order_by(questions.c.id.in_(in_paper))
    query = query.order_by(questions.c.id)
    if user["role"] == "teacher":
        query = query.where(questions.c.created_by == user["id"])
    if difficulty is not None:
        query = query.where(questions.c.difficulty == difficulty)
    if status is not None:
        query = query.where(questions.c.status == status)
    if keyword.strip():
        term = keyword.strip()
        match = questions.c.stem.contains(term, autoescape=True)
        if include_topics:
            match = match | questions.c.id.in_(matching_topic_questions(connection, term))
        query = query.where(match)
    if page is None:
        rows = [serialize(row) for row in connection.execute(query).mappings()]
        return add_knowledge_point_names(connection, rows) if include_topics else rows
    result = paginate(connection, query, page)
    result["items"] = [serialize(row) for row in result["items"]]
    if include_topics:
        add_knowledge_point_names(connection, result["items"])
    return result


def owned_question(connection, question_id, teacher_id):
    row = connection.execute(select(questions).where(questions.c.id == question_id)).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "题目不存在")
    if row["created_by"] != teacher_id:
        raise HTTPException(403, "只能管理自己创建的题目")
    return row


def change_question(connection, question_id, teacher_id, *, payload=None, status=None):
    row = owned_question(connection, question_id, teacher_id)
    if row["status"] == "approved" or row["status"] == status:
        raise HTTPException(400, "当前审核状态不允许此操作")
    values = payload.model_dump() if payload is not None else {"status": status}
    statement = update(questions).where(questions.c.id == question_id).values(**values).returning(questions)
    return serialize(connection.execute(statement).mappings().one())


def question_reference_count(connection, question_id, teacher_id):
    owned_question(connection, question_id, teacher_id)
    return connection.scalar(select(func.count()).select_from(exam_question_references).where(
        exam_question_references.c.question_id == question_id,
    ))


def delete_question(connection, question_id, teacher_id, *, check_learning_reference):
    count = question_reference_count(connection, question_id, teacher_id)
    if count:
        raise HTTPException(400, f"这道题曾被 {count} 份试卷使用，不能删除")
    reason = check_learning_reference(connection, question_id)
    if reason:
        raise HTTPException(400, reason)
    connection.execute(delete(questions).where(questions.c.id == question_id))
    return {"id": question_id}


def create_question(connection, payload, creator_id):
    statement = insert(questions).values(
        **payload.model_dump(), status="draft", created_by=creator_id, created_at=utcnow(),
    ).returning(questions)
    return serialize(connection.execute(statement).mappings().one())
