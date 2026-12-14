import json
import re
from dataclasses import dataclass
from typing import Annotated, Callable

from langchain.agents.middleware import wrap_tool_call
from langchain.tools import ToolRuntime, tool
from langchain_core.messages import ToolMessage
from pydantic import Field
from sqlalchemy import or_, select
from sqlalchemy.engine import Engine
from starlette.exceptions import HTTPException

from . import exams, knowledge, practice, reports, review
from .identity import list_classes
from .questions import public_question
from .storage import locked_write, questions, users


@dataclass
class TutorContext:
    engine: Engine
    clock: Callable
    user: dict
    message: str
    scene: str
    emit: Callable
    class_id: int | None = None
    needs_class: bool = False
    solving: bool = False
    reference_ids: tuple[int, ...] = ()
    observe_tool: Callable[[str, dict], None] | None = None
    directed_practice_ids: tuple[int, ...] = ()
    explained_mistake: bool = False
    similar_question_id: int | None = None


Id = Annotated[int, Field(gt=0)]
Search = Annotated[str, Field(min_length=1, max_length=100)]
Difficulty = Annotated[int, Field(ge=1, le=3)]


def matching_points(connection, keyword):
    key = keyword.strip().casefold()
    rows = connection.execute(select(knowledge.points).order_by(knowledge.points.c.id)).mappings()
    return [point for point in rows if key and any(
        key in name.casefold() for name in [point["name"], *point["aliases"]]
    )]


def point_name(row):
    return {"id": row["id"], "name": row["name"]}


@tool
def search_questions(runtime: ToolRuntime[TutorContext], keyword: Search, limit: Id = 5,
                     difficulty: Difficulty | None = None):
    """按题干、知识点名称或别名搜已通过的题。可指定难度 1 简单、2 中等、3 困难和题量。返回题号、公开题目和实际难度。"""
    ctx = runtime.context
    with ctx.engine.connect() as connection:
        points = matching_points(connection, keyword)
        query = select(questions).where(questions.c.status == "approved", or_(
            questions.c.stem.contains(keyword.strip(), autoescape=True),
            practice.sharing_knowledge_points([point["id"] for point in points]),
        ))
        if difficulty is not None:
            query = query.where(questions.c.difficulty == difficulty)
        if ctx.user["role"] == "student":
            query = query.where(questions.c.id.not_in(review.protected_questions(ctx.user["id"])))
        rows = connection.execute(query.order_by(questions.c.id).limit(min(limit, 20))).mappings()
        return {"items": [public_question(row) | {"id": row["id"], "difficulty": row["difficulty"]} for row in rows]}


@tool
def find_knowledge(runtime: ToolRuntime[TutorContext], keyword: Search):
    """按名称或别名找化学知识点。"""
    with runtime.context.engine.connect() as connection:
        return {"items": [
            point_name(row) | {"aliases": row["aliases"]}
            for row in matching_points(connection, keyword)[:20]
        ]}


@tool
def knowledge_map(runtime: ToolRuntime[TutorContext], point_id: Id):
    """查询已确认知识点及其直接上级和下级。"""
    with runtime.context.engine.connect() as connection:
        row = knowledge.point(connection, point_id)
        parent = knowledge.point(connection, row["parent_id"]) if row["parent_id"] else None
        children = connection.execute(select(knowledge.points).where(
            knowledge.points.c.parent_id == point_id,
        ).order_by(knowledge.points.c.id).limit(20)).mappings()
        return {"point": point_name(row), "parent": point_name(parent) if parent else None,
                "children": [point_name(child) for child in children]}


@tool
def student_profile(runtime: ToolRuntime[TutorContext]):
    """现查本人的真实弱项、最近五次已判分成绩、待复习数和掌握度。"""
    ctx = runtime.context
    with ctx.engine.connect() as connection:
        return reports.student_report(connection, ctx.user["id"], ctx.clock())


@tool
def explain_mistake(runtime: ToolRuntime[TutorContext], question_id: Id):
    """查询本人实际答错且未受考试保护的题目和答错材料。"""
    ctx = runtime.context
    with ctx.engine.connect() as connection:
        row, _, previous, wrong = review.review_context(connection, ctx.user["id"], question_id)
        if previous is not None and previous["wrong_at"] is not None:
            wrong = previous["wrong_answer"]
        if wrong is None:
            raise HTTPException(404, "未找到本人的错答")
        if ctx.scene != "practice":
            similar = practice.similar_question(connection, ctx.user["id"], question_id)
            ctx.explained_mistake = True
            ctx.similar_question_id = similar["id"] if similar is not None else None
        return public_question(row) | {"id": question_id, "student_answer": wrong,
                                       "answer": row["answer"], "explanation": row["explanation"]}


@tool
def due_review(runtime: ToolRuntime[TutorContext]):
    """按到期顺序找本人今天到期的复习任务。"""
    ctx = runtime.context
    with ctx.engine.connect() as connection:
        result = review.due_list(connection, ctx.user["id"], ctx.clock(), 1)
        return {"total": result["total"], "items": [
            {key: row[key] for key in ("question_id", "stem", "level", "due_at")}
            for row in result["items"][:10]
        ]}


@tool
def recommend_practice(runtime: ToolRuntime[TutorContext], limit: Id = 3, topic: Search | None = None,
                       difficulty: Difficulty | None = None):
    """生成可带到练习页的题单。显式指定知识点就传 topic，按名称或别名筛选，不把弱项作为额外条件。显式难度为 1 简单、2 中等、3 困难。"""
    ctx = runtime.context
    student_id = ctx.user["id"]
    ids = []
    with ctx.engine.connect() as connection:
        _, level, _ = practice.progress(connection, student_id)
        candidates = practice.eligible_questions(student_id)
        directed = topic is not None or difficulty is not None
        if topic is not None:
            points = matching_points(connection, topic)
            candidates = candidates.where(practice.sharing_knowledge_points([point["id"] for point in points]))
        if difficulty is not None:
            candidates = candidates.where(questions.c.difficulty == difficulty)
        recent = practice.recent_questions(connection, student_id) if directed else []
        for _ in range(min(limit, 5)):
            remaining = candidates.where(questions.c.id.not_in(ids))
            if directed:
                row = practice.pick_question(connection, remaining, recent, level)
            else:
                row, _ = practice.adaptive_question(connection, remaining, student_id, level)
            if row is None:
                break
            ids.append(row["id"])
        if directed:
            ctx.directed_practice_ids = tuple(ids)
    return {"question_ids": ids}


def requested_question(message, reference_ids=()):
    target = r"(?:题号\s*|第\s*)?[#＃]?\s*(\d+)\s*(?:号题|题)?"
    subject = r"(?:搜到的唯一一道题|刚查到的题|这道题|这题)"
    prefix = r"(?:请\s*)?(?:(?:能否|能不能|能|可以)\s*)?(?:(?:帮我|给我)\s*)?"
    action = r"(?:加(?:回|入|到)?|添加到|放入)\s*(?:我的\s*)?复习(?:队列|任务)?"
    suffix = r"(?:吗|吧)?[。！!？?\s]*"
    for pattern in (
        rf"{prefix}(?:把|将)\s*{target}\s*{action}",
        rf"{prefix}{target}\s*{action}",
        rf"{prefix}{action}\s*{target}",
    ):
        matched = re.fullmatch(pattern + suffix, message.strip())
        if matched and 0 < int(matched[1]) < 2**63:
            return int(matched[1])
    if len(reference_ids) == 1 and re.fullmatch(
        rf"{prefix}(?:把|将)\s*{subject}\s*{action}{suffix}", message.strip(),
    ):
        return reference_ids[0]
    return None


@tool
def add_review(runtime: ToolRuntime[TutorContext], question_id: Id):
    """用户明确要求加入或加回复习并指定唯一题号时，为本人安排复习。"""
    ctx = runtime.context
    if question_id != requested_question(ctx.message, ctx.reference_ids):
        return {"message": "请明确指定要加入复习的一道题，例如：请把第 1 题加入复习"}
    with locked_write(ctx.engine) as connection:
        if not authorized(connection, ctx, "add_review"):
            raise HTTPException(403, "无权执行此操作")
        return review.add_task(connection, ctx.user["id"], question_id, ctx.clock())


def score_projection(row):
    return {"status": row["status"], "score": row["score"], "questions": [
        {"correct": question["correct"]} for question in row.get("questions", [])[:50]
    ]}


def selected_class(connection, ctx):
    classes = [{key: row[key] for key in ("id", "name")} for row in list_classes(connection, ctx.user)]
    if ctx.class_id in {row["id"] for row in classes}:
        return ctx.class_id
    if ctx.class_id is None and len(classes) == 1:
        return classes[0]["id"]
    if classes:
        ctx.needs_class = True
        ctx.emit("tool", {"message": "请选择班级", "classes": classes})
        raise HTTPException(409, "请等待教师选择班级")
    raise HTTPException(403, "当前没有可查询的班级")


@tool("exam_results")
def student_exam_results(runtime: ToolRuntime[TutorContext], attempt_id: Id):
    """按本人作答记录编号查询成绩和逐题对错。"""
    ctx = runtime.context
    with ctx.engine.connect() as connection:
        return score_projection(exams.student_result(connection, attempt_id, ctx.user["id"]))


@tool("exam_results")
def teacher_exam_results(runtime: ToolRuntime[TutorContext], paper_id: Id):
    """按试卷编号查询当前班级本人发布的考试结果。"""
    ctx = runtime.context
    with ctx.engine.connect() as connection:
        class_id = selected_class(connection, ctx)
        result = exams.teacher_results(connection, paper_id, class_id, ctx.user["id"])
        return {"graded_count": result["graded_count"], "average_score": result["average_score"], "items": [
            score_projection(row) for row in result["items"][:20]
        ]}


@tool
def class_report(runtime: ToolRuntime[TutorContext]):
    """查询当前授权班级的发布考试和班级知识点弱项概况。"""
    ctx = runtime.context
    with ctx.engine.connect() as connection:
        class_id = selected_class(connection, ctx)
        return reports.classroom_overview(connection, ctx.user["id"], class_id)


COMMON = (search_questions, find_knowledge, knowledge_map)
CATALOG = {
    "teacher": COMMON + (teacher_exam_results, class_report,),
    "student": COMMON + (student_exam_results, student_profile, explain_mistake, due_review, recommend_practice, add_review),
}
LABELS = {
    "search_questions": "正在搜题", "find_knowledge": "正在查知识点", "knowledge_map": "正在查知识地图",
    "exam_results": "正在查考试结果", "class_report": "正在查班级概况", "student_profile": "正在查你的学习情况",
    "explain_mistake": "正在查你的错题", "due_review": "正在查到期复习", "recommend_practice": "正在为你选题",
    "add_review": "正在安排复习",
}


def authorized(connection, ctx, name):
    role = connection.scalar(select(users.c.role).where(users.c.id == ctx.user["id"]))
    return role == ctx.user["role"] and name in {item.name for item in CATALOG.get(role, ())}


@wrap_tool_call
async def public_tool_events(request, handler):
    ctx = request.runtime.context
    name = request.tool_call["name"]
    with ctx.engine.connect() as connection:
        allowed = authorized(connection, ctx, name)
    if not allowed or ctx.needs_class:
        return ToolMessage(content="当前无法执行该查询", tool_call_id=request.tool_call["id"])
    ctx.emit("tool", {"name": name, "message": LABELS[name]})
    try:
        result = await handler(request)
    except HTTPException as error:
        return ToolMessage(content=str(error.detail), tool_call_id=request.tool_call["id"])
    except Exception:
        return ToolMessage(content="暂时没查到，请检查参数或稍后重试", tool_call_id=request.tool_call["id"])
    if isinstance(result, ToolMessage) and result.status == "error":
        return ToolMessage(content="工具参数无效，请核对后再查询", tool_call_id=request.tool_call["id"])
    if ctx.observe_tool is not None:
        ctx.observe_tool(name, request.tool_call["args"])
    if name in {"search_questions", "recommend_practice"} and isinstance(result, ToolMessage):
        try:
            data = json.loads(result.content)
            ids = [row["id"] for row in data["items"]] if name == "search_questions" else data["question_ids"]
        except (ValueError, KeyError, TypeError):
            ids = []
        ctx.reference_ids = tuple(ids)
        if ids and name == "recommend_practice" and not ctx.directed_practice_ids:
            ctx.emit("tool", {"name": name, "message": "题单已生成", "question_ids": ids})
    return result
