from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, Field, StringConstraints, ValidationError
from sqlalchemy import Boolean, Column, DateTime, Integer, JSON, String, Table, insert, select, update
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from starlette.exceptions import HTTPException

from . import exams
from .questions import QuestionInput, create_question, owned_question
from .storage import metadata, utcnow

tasks = Table(
    "teacher_tasks", metadata,
    Column("id", String, primary_key=True), Column("teacher_id", Integer),
    Column("title", String), Column("view", String), Column("search", String), Column("paper_id", Integer),
    Column("updated_at", DateTime(timezone=True)),
    Column("deleted_at", DateTime(timezone=True)), Column("title_edited", Boolean),
)
proposals = Table(
    "teacher_proposals", metadata,
    Column("id", String, primary_key=True), Column("task_id", String),
    Column("payload", JSON), Column("version", Integer), Column("saved", JSON),
    Column("created_at", DateTime(timezone=True)),
)


class TaskInput(BaseModel):
    title: str = Field(default="新任务", max_length=80)


class TaskRename(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class TaskView(BaseModel):
    view: Literal["selection", "questions", "exams", "knowledge", "class", "report", "proposal"]
    search: str = Field(default="", max_length=1000)
    paper_id: int | None = Field(default=None, gt=0)


class ProposalEdit(BaseModel):
    version: int = Field(ge=1)
    questions: list[QuestionInput] | None = Field(default=None, min_length=1, max_length=20)
    question_ids: list[int] | None = None
    name: str | None = Field(default=None, max_length=120)


class ProposalSave(BaseModel):
    version: int = Field(ge=1)
    selected: list[int] | None = Field(default=None, min_length=1, max_length=20)


def legacy_task_id(teacher_id):
    return f"legacy-{teacher_id}"


def list_tasks(connection, teacher_id):
    connection.execute(sqlite_insert(tasks).values(
        id=legacy_task_id(teacher_id), teacher_id=teacher_id,
        title="历史对话", view="selection", updated_at=utcnow(),
    ).on_conflict_do_nothing())
    return [dict(row) for row in connection.execute(select(tasks).where(
        tasks.c.teacher_id == teacher_id, tasks.c.deleted_at.is_(None),
    ).order_by(tasks.c.updated_at.desc(), tasks.c.id)).mappings()]


def create_task(connection, teacher_id, title):
    return dict(connection.execute(insert(tasks).values(
        id=uuid4().hex, teacher_id=teacher_id, title=title.strip() or "新任务",
        view="selection", updated_at=utcnow(),
    ).returning(tasks)).mappings().one())


def owned_task(connection, teacher_id, task_id):
    task = connection.execute(select(tasks).where(
        tasks.c.teacher_id == teacher_id, tasks.c.id == task_id, tasks.c.deleted_at.is_(None),
    )).mappings().one_or_none()
    if task is None:
        raise HTTPException(404, "任务不存在")
    return dict(task)


def legacy_task_deleted(connection, teacher_id):
    return connection.scalar(select(tasks.c.deleted_at).where(tasks.c.id == legacy_task_id(teacher_id))) is not None


def update_task(connection, task, **values):
    return dict(connection.execute(update(tasks).where(tasks.c.id == task["id"]).values(
        updated_at=utcnow(), **values,
    ).returning(tasks)).mappings().one())


def delete_task(connection, task):
    update_task(connection, task, deleted_at=utcnow())
    return {"id": task["id"]}


def task_proposals(connection, task):
    rows = connection.execute(select(proposals).where(
        proposals.c.task_id == task["id"],
    ).order_by(proposals.c.created_at.desc(), proposals.c.id)).mappings().all()
    return [dict(row) | {"stale": is_stale(connection, task, row)} for row in rows]


def owned_proposal(connection, task, proposal_id):
    row = connection.execute(select(proposals).where(
        proposals.c.task_id == task["id"], proposals.c.id == proposal_id,
    )).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "建议不存在")
    return dict(row)


def add_proposal(connection, task, payload):
    return dict(connection.execute(insert(proposals).values(
        id=uuid4().hex, task_id=task["id"], payload=payload, version=1, created_at=utcnow(),
    ).returning(proposals)).mappings().one())


def eligible_questions(connection, teacher_id, ids):
    if len(ids) != len(set(ids)):
        raise HTTPException(400, "同一道题只能入卷一次")
    rows = [owned_question(connection, question_id, teacher_id) for question_id in ids]
    if any(row["status"] != "approved" for row in rows):
        raise HTTPException(400, "只能添加本人已通过的题目")
    return [{key: row[key] for key in ("id", "stem", "type", "options", "answer", "explanation", "difficulty")}
            for row in rows]


def check_version(proposal, version):
    if proposal["version"] != version:
        raise HTTPException(409, "草稿已更新，请重新打开建议")


def validate_base(connection, teacher_id, payload):
    target = payload.get("paper_id")
    if target is None:
        return
    paper = exams.paper_detail(connection, target, teacher_id)
    if paper["status"] != "draft" or paper["revision"] != payload["base_revision"]:
        raise HTTPException(409, "试卷已有更新，请重新生成建议或选择目标")


def validate_source(connection, task, payload):
    if "source_id" not in payload:
        return None
    source = owned_proposal(connection, task, payload["source_id"])
    if source["saved"] is not None or source["version"] != payload["source_version"]:
        raise HTTPException(409, "原题目草稿已有更新，请重新选择修改目标")
    return source


def is_stale(connection, task, proposal):
    if proposal["saved"] is not None:
        return False
    try:
        validate_base(connection, task["teacher_id"], proposal["payload"])
        validate_source(connection, task, proposal["payload"])
    except HTTPException as failure:
        if failure.status_code in (403, 404, 409):
            return True
        raise
    return False


def edit_proposal(connection, task, proposal, fields):
    check_version(proposal, fields.version)
    if proposal["saved"] is not None:
        raise HTTPException(409, "该草稿已保存")
    payload = dict(proposal["payload"])
    validate_source(connection, task, payload)
    if payload["kind"] == "questions" and fields.questions is not None:
        payload["questions"] = [question.model_dump() for question in fields.questions]
    elif payload["kind"] == "paper" and fields.question_ids is not None:
        validate_base(connection, task["teacher_id"], payload)
        payload["questions"] = eligible_questions(connection, task["teacher_id"], fields.question_ids)
        if payload.get("paper_id") is None and fields.name is not None:
            payload["name"] = fields.name.strip()
    else:
        raise HTTPException(400, "请提供与草稿类型一致的内容")
    return dict(connection.execute(update(proposals).where(proposals.c.id == proposal["id"]).values(
        payload=payload, version=proposal["version"] + 1,
    ).returning(proposals)).mappings().one())


def save_proposal(connection, task, proposal, fields):
    check_version(proposal, fields.version)
    if proposal["saved"] is not None:
        return proposal["saved"]
    teacher_id = task["teacher_id"]
    payload = proposal["payload"]
    source = validate_source(connection, task, payload)
    if payload["kind"] == "questions":
        questions = payload["questions"]
        selected = fields.selected if fields.selected is not None else list(range(len(questions)))
        if not selected or len(set(selected)) != len(selected) or any(not 0 <= index < len(questions) for index in selected):
            raise HTTPException(400, "请选择有效且不重复的题目")
        try:
            validated = [QuestionInput.model_validate(questions[index]) for index in selected]
        except ValidationError as error:
            raise HTTPException(400, "当前题目草稿不符合建题规则") from error
        saved = {"question_ids": [create_question(connection, question, teacher_id)["id"] for question in validated]}
    else:
        validate_base(connection, teacher_id, payload)
        ids = [question["id"] for question in payload["questions"]]
        eligible_questions(connection, teacher_id, ids)
        paper_id = payload.get("paper_id")
        if paper_id is None:
            if not payload["name"].strip():
                raise HTTPException(400, "请填写试卷名称")
            paper_id = exams.create_paper(connection, teacher_id, payload["name"])["id"]
        exams.replace_paper_questions(connection, paper_id, teacher_id, ids)
        update_task(connection, task, paper_id=paper_id, view="exams", search=f"?paperId={paper_id}")
        saved = {"paper_id": paper_id}
    connection.execute(update(proposals).where(proposals.c.id == proposal["id"]).values(saved=saved))
    if source is not None:
        connection.execute(update(proposals).where(proposals.c.id == source["id"]).values(saved=saved))
    return saved
