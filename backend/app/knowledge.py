from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from starlette.exceptions import HTTPException

from .knowledge_tables import knowledge_points as points, question_knowledge_points as links
from .questions import owned_question
from .storage import questions

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
MERGE_FORBIDDEN = "只能合并本人有权调整的归类。请先在题库调整本人题目的归类。"


class PointInput(BaseModel):
    name: Name
    aliases: list[Name] = Field(default_factory=list)
    parent_id: int | None = None


class MergeInput(BaseModel):
    target_id: int


class LinkInput(BaseModel):
    knowledge_point_id: int
    weight: Annotated[float, Field(gt=0, allow_inf_nan=False)] = 1


class ClassificationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    links: list[LinkInput]

    @field_validator("links")
    @classmethod
    def unique_points(cls, value):
        if len({item.knowledge_point_id for item in value}) != len(value):
            raise ValueError("请勿重复关联同一知识点")
        return value


def points_with_question_count(teacher_id):
    count = select(func.count()).select_from(links.join(
        questions, questions.c.id == links.c.question_id,
    )).where(links.c.knowledge_point_id == points.c.id, questions.c.created_by == teacher_id).scalar_subquery()
    return select(points, count.label("question_count"))


def list_points(connection, teacher_id):
    query = points_with_question_count(teacher_id).order_by(points.c.id)
    return [dict(row) for row in connection.execute(query).mappings()]


def point(connection, point_id):
    row = connection.execute(select(points).where(points.c.id == point_id)).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "知识点不存在")
    return row


def detail(connection, point_id, teacher_id):
    query = points_with_question_count(teacher_id).where(points.c.id == point_id)
    node = connection.execute(query).mappings().one_or_none()
    if node is None:
        raise HTTPException(404, "知识点不存在")
    return dict(node)


def point_values(connection, payload, point_id=None):
    if payload.parent_id is not None:
        parent = point(connection, payload.parent_id)
        if parent["id"] == point_id or (point_id is not None and parent["parent_id"] == point_id):
            raise HTTPException(400, "不能选择自己或下级作为上级")
        if parent["parent_id"] is not None:
            raise HTTPException(400, "知识点最多两层")
        if point_id is not None and connection.scalar(
            select(points.c.id).where(points.c.parent_id == point_id).limit(1),
        ) is not None:
            raise HTTPException(400, "该知识点还有下级，不能设为子知识点")
    aliases = list(dict.fromkeys(alias for alias in payload.aliases if alias != payload.name))
    return {"name": payload.name, "aliases": aliases, "parent_id": payload.parent_id}


def create(connection, teacher_id, payload):
    return dict(connection.execute(insert(points).values(
        **point_values(connection, payload), created_by=teacher_id,
    ).returning(points)).mappings().one())


def require_point_owner(connection, teacher_id, point_id):
    if point(connection, point_id)["created_by"] != teacher_id:
        raise HTTPException(403, "只能管理本人创建的知识点")


def edit(connection, teacher_id, point_id, payload):
    require_point_owner(connection, teacher_id, point_id)
    connection.execute(update(points).where(points.c.id == point_id).values(
        **point_values(connection, payload, point_id),
    ))
    return detail(connection, point_id, teacher_id)


def remove(connection, teacher_id, point_id):
    require_point_owner(connection, teacher_id, point_id)
    if connection.scalar(select(points.c.id).where(points.c.parent_id == point_id).limit(1)) is not None:
        raise HTTPException(409, "该知识点还有下级，请先调整下级知识点")
    if connection.scalar(select(links.c.question_id).where(links.c.knowledge_point_id == point_id).limit(1)) is not None:
        raise HTTPException(409, "该知识点仍有关联题目，请先调整题目归类或合并知识点")
    connection.execute(delete(points).where(points.c.id == point_id))
    return {"id": point_id}


def classification(connection, question_id, teacher_id):
    owned_question(connection, question_id, teacher_id)
    query = select(links.c.knowledge_point_id, links.c.weight).where(
        links.c.question_id == question_id,
    ).order_by(links.c.knowledge_point_id)
    return [dict(row) for row in connection.execute(query).mappings()]


def set_classification(connection, question_id, teacher_id, payload):
    owned_question(connection, question_id, teacher_id)
    for link in payload.links:
        point(connection, link.knowledge_point_id)
    connection.execute(delete(links).where(links.c.question_id == question_id))
    values = [link.model_dump() for link in payload.links]
    if values:
        connection.execute(insert(links), [{"question_id": question_id, **link} for link in values])
    return values


def merge(connection, teacher_id, source_id, target_id):
    source = point(connection, source_id)
    target = point(connection, target_id)
    if source["created_by"] != teacher_id or target["created_by"] != teacher_id:
        raise HTTPException(403, MERGE_FORBIDDEN)
    if source_id == target_id or target["parent_id"] == source_id:
        raise HTTPException(400, "不能合并到自己或下级")
    children = points.c.parent_id == source_id
    if connection.scalar(select(points.c.id).where(children, points.c.created_by != teacher_id).limit(1)) is not None:
        raise HTTPException(403, MERGE_FORBIDDEN)
    if target["parent_id"] is not None and connection.scalar(select(points.c.id).where(children).limit(1)) is not None:
        raise HTTPException(400, "合并后知识点将超过两层")
    source_links = links.c.knowledge_point_id == source_id
    if connection.scalar(select(links.c.question_id).join(
        questions, questions.c.id == links.c.question_id,
    ).where(source_links, questions.c.created_by != teacher_id).limit(1)) is not None:
        raise HTTPException(403, MERGE_FORBIDDEN)

    aliases = list(dict.fromkeys(alias for alias in [
        *target["aliases"], source["name"], *source["aliases"],
    ] if alias != target["name"]))
    connection.execute(update(points).where(points.c.id == target_id).values(aliases=aliases))
    connection.execute(update(points).where(children).values(parent_id=target_id))
    for link in connection.execute(select(links).where(source_links)).mappings():
        statement = sqlite_insert(links).values(
            question_id=link["question_id"], knowledge_point_id=target_id, weight=link["weight"],
        )
        connection.execute(statement.on_conflict_do_update(
            index_elements=[links.c.question_id, links.c.knowledge_point_id],
            set_={"weight": func.max(links.c.weight, statement.excluded.weight)},
        ))
    connection.execute(delete(links).where(source_links))
    connection.execute(delete(points).where(points.c.id == source_id))
    return detail(connection, target_id, teacher_id)
