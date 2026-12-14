from contextlib import asynccontextmanager

from typing import Annotated, Literal

from fastapi import APIRouter, FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from fastapi.security import HTTPBearer
from pydantic import BaseModel, ConfigDict, StringConstraints
from starlette.concurrency import run_in_threadpool
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException

from . import admin_queries, chat, exams, knowledge, learning_stats, practice, reports, review, teacher_workspace as workspace
from .identity import Credentials, Identity, RefreshInput, list_classes, require_role, unauthorized
from .questions import (
    QuestionInput, ReviewInput, change_question, create_question, delete_question, list_questions,
    question_reference_count, search_questions,
)
from .storage import DEFAULT_DATABASE, database_engine, initialize, locked_write, utcnow


Page = Annotated[int, Query(ge=1, le=100000000)]
EXAM_WRITE_TIMEOUT_MS = 12_000


class PaperInput(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class AnswersInput(BaseModel):
    answers: dict[int, str]


class AnswerInput(BaseModel):
    answer: str


class RetryInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


def success(data):
    return {"success": True, "data": data, "error": None}


def failure(status, code, message, headers=None):
    return JSONResponse(
        status_code=status, headers=headers,
        content={"success": False, "data": None, "error": {"code": code, "message": message}},
    )


def create_app(database=DEFAULT_DATABASE, *, clock=utcnow, chat_archive=None, observe_tool=None, pilot=False):
    engine = database_engine(database)
    identity = Identity(engine, clock, pilot=pilot)
    bearer = HTTPBearer(auto_error=False)
    tutor = chat.Tutor(engine, clock, database, archive=chat_archive, observe_tool=observe_tool)

    @asynccontextmanager
    async def lifespan(_app):
        try:
            identity.load_signing_settings()
            initialize(engine)
            yield
        finally:
            await tutor.close()
            engine.dispose()

    app = FastAPI(lifespan=lifespan, openapi_url=None if pilot else "/openapi.json")

    @app.exception_handler(HTTPException)
    async def http_error(_request: Request, error: HTTPException):
        detail = error.detail
        if isinstance(detail, dict):
            return failure(error.status_code, detail["code"], detail["message"], error.headers)
        return failure(error.status_code, f"HTTP_{error.status_code}", str(detail), error.headers)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, error: RequestValidationError):
        message = error.errors()[0]["msg"]
        return failure(422, "VALIDATION_ERROR", message.removeprefix("Value error, "))

    @app.exception_handler(SQLAlchemyError)
    async def storage_error(_request: Request, _error: SQLAlchemyError):
        return failure(500, "STORAGE_ERROR", "暂时无法访问数据，请重试")

    def protected_router(*roles):
        class ProtectedRoute(APIRoute):
            def get_route_handler(self):
                handler = super().get_route_handler()

                async def authenticate(request: Request):
                    # Establish identity before parsing or validating the request body.
                    credentials = await bearer(request)
                    if credentials is None:
                        raise unauthorized()
                    user = await run_in_threadpool(identity.user, credentials.credentials)
                    require_role(user, *roles)
                    request.state.user = user
                    return await handler(request)

                return authenticate

        return APIRouter(route_class=ProtectedRoute)

    readers = protected_router("teacher", "admin")
    administrators = protected_router("admin")
    writers = protected_router("teacher")
    students = protected_router("student")
    tutors = protected_router("student", "teacher")

    def check_chat_task(user, task_id):
        if task_id:
            require_role(user, "teacher")
            with engine.connect() as connection:
                workspace.owned_task(connection, user["id"], task_id)
        elif user["role"] == "teacher":
            with engine.connect() as connection:
                if workspace.legacy_task_deleted(connection, user["id"]):
                    raise HTTPException(404, "历史对话已删除，请新建任务")

    @tutors.post("/api/chat")
    async def chat_message(payload: chat.ChatInput, request: Request):
        user = request.state.user
        check_chat_task(user, payload.task_id)
        return tutor.response(user, payload)

    @tutors.get("/api/chat/history")
    async def chat_history(request: Request, task_id: str | None = None):
        user = request.state.user
        check_chat_task(user, task_id)
        return success(await tutor.history(user, task_id))

    @writers.get("/api/teacher/tasks")
    def task_list(request: Request):
        with locked_write(engine) as connection:
            return success(workspace.list_tasks(connection, request.state.user["id"]))

    @writers.post("/api/teacher/tasks", status_code=201)
    def task_create(payload: workspace.TaskInput, request: Request):
        with engine.begin() as connection:
            return success(workspace.create_task(connection, request.state.user["id"], payload.title))

    @writers.get("/api/teacher/tasks/{task_id}")
    def task_detail(task_id: str, request: Request):
        with engine.connect() as connection:
            task = workspace.owned_task(connection, request.state.user["id"], task_id)
            return success(task | {"proposals": workspace.task_proposals(connection, task)})

    @writers.patch("/api/teacher/tasks/{task_id}")
    def task_view(task_id: str, payload: workspace.TaskView, request: Request):
        teacher_id = request.state.user["id"]
        with locked_write(engine) as connection:
            task = workspace.owned_task(connection, teacher_id, task_id)
            if payload.paper_id is not None:
                exams.paper_detail(connection, payload.paper_id, teacher_id)
            return success(workspace.update_task(connection, task, **payload.model_dump(exclude_unset=True)))

    @writers.patch("/api/teacher/tasks/{task_id}/title")
    def task_rename(task_id: str, payload: workspace.TaskRename, request: Request):
        with locked_write(engine) as connection:
            task = workspace.owned_task(connection, request.state.user["id"], task_id)
            return success(workspace.update_task(connection, task, title=payload.title, title_edited=True))

    @writers.delete("/api/teacher/tasks/{task_id}")
    def task_delete(task_id: str, request: Request):
        with locked_write(engine) as connection:
            task = workspace.owned_task(connection, request.state.user["id"], task_id)
            return success(workspace.delete_task(connection, task))

    @writers.patch("/api/teacher/tasks/{task_id}/proposals/{proposal_id}")
    def proposal_edit(task_id: str, proposal_id: str, payload: workspace.ProposalEdit, request: Request):
        with locked_write(engine) as connection:
            task = workspace.owned_task(connection, request.state.user["id"], task_id)
            proposal = workspace.owned_proposal(connection, task, proposal_id)
            return success(workspace.edit_proposal(connection, task, proposal, payload))

    @writers.post("/api/teacher/tasks/{task_id}/proposals/{proposal_id}/save")
    def proposal_save(task_id: str, proposal_id: str, payload: workspace.ProposalSave, request: Request):
        with locked_write(engine) as connection:
            task = workspace.owned_task(connection, request.state.user["id"], task_id)
            proposal = workspace.owned_proposal(connection, task, proposal_id)
            return success(workspace.save_proposal(connection, task, proposal, payload))

    @app.get("/api/health")
    def health():
        return success({"status": "ok"})

    @app.post("/api/auth/login")
    def login(payload: Credentials):
        return success(identity.login(payload))

    @app.post("/api/auth/refresh")
    def refresh(payload: RefreshInput):
        return success(identity.refresh(payload.refresh_token))

    @readers.get("/api/questions")
    def questions_index(
        request: Request,
        difficulty: Annotated[int | None, Query(ge=1, le=3)] = None,
        status: Literal["draft", "pending", "approved"] | None = None,
        keyword: str = "",
        page: Annotated[int | None, Query(ge=1, le=100000000)] = None,
        include_topics: bool = False,
    ):
        with engine.connect() as connection:
            return success(list_questions(connection, request.state.user, difficulty, status, keyword, page,
                                          include_topics=include_topics))

    @students.get("/api/student/questions")
    def questions_search(request: Request, keyword: str = "", page: Page = 1):
        with engine.connect() as connection:
            connection.exec_driver_sql("BEGIN")
            excluded = review.protected_questions(request.state.user["id"])
            return success(search_questions(connection, keyword, page, excluded))

    @writers.put("/api/questions/{question_id}")
    def questions_edit(question_id: int, payload: QuestionInput, request: Request):
        with locked_write(engine) as connection:
            return success(change_question(connection, question_id, request.state.user["id"], payload=payload))

    @writers.get("/api/teacher/knowledge")
    def points_index(request: Request):
        with engine.connect() as connection:
            return success(knowledge.list_points(connection, request.state.user["id"]))

    @writers.post("/api/teacher/knowledge", status_code=201)
    def points_create(payload: knowledge.PointInput, request: Request):
        with locked_write(engine) as connection:
            return success(knowledge.create(connection, request.state.user["id"], payload))

    @writers.get("/api/teacher/knowledge/{point_id}")
    def points_detail(point_id: int, request: Request):
        with engine.connect() as connection:
            return success(knowledge.detail(connection, point_id, request.state.user["id"]))

    @writers.put("/api/teacher/knowledge/{point_id}")
    def points_edit(point_id: int, payload: knowledge.PointInput, request: Request):
        with locked_write(engine) as connection:
            return success(knowledge.edit(connection, request.state.user["id"], point_id, payload))

    @writers.delete("/api/teacher/knowledge/{point_id}")
    def points_delete(point_id: int, request: Request):
        with locked_write(engine) as connection:
            return success(knowledge.remove(connection, request.state.user["id"], point_id))

    @writers.post("/api/teacher/knowledge/{point_id}/merge")
    def points_merge(point_id: int, payload: knowledge.MergeInput, request: Request):
        with locked_write(engine) as connection:
            return success(knowledge.merge(connection, request.state.user["id"], point_id, payload.target_id))

    @writers.get("/api/questions/{question_id}/classification")
    def questions_classification(question_id: int, request: Request):
        with engine.connect() as connection:
            return success(knowledge.classification(connection, question_id, request.state.user["id"]))

    @writers.put("/api/questions/{question_id}/classification")
    def questions_classify(question_id: int, payload: knowledge.ClassificationInput, request: Request):
        with locked_write(engine) as connection:
            return success(knowledge.set_classification(connection, question_id, request.state.user["id"], payload))

    @writers.patch("/api/questions/{question_id}/status")
    def questions_review(question_id: int, payload: ReviewInput, request: Request):
        with locked_write(engine) as connection:
            return success(change_question(connection, question_id, request.state.user["id"], status=payload.status))

    @writers.get("/api/questions/{question_id}/references")
    def questions_references(question_id: int, request: Request):
        with engine.connect() as connection:
            count = question_reference_count(connection, question_id, request.state.user["id"])
            return success({"reference_count": count, "learning_reference": review.question_learning_reference(connection, question_id)})

    @writers.delete("/api/questions/{question_id}")
    def questions_delete(question_id: int, request: Request):
        with locked_write(engine) as connection:
            return success(delete_question(
                connection, question_id, request.state.user["id"], check_learning_reference=review.question_learning_reference,
            ))

    @writers.post("/api/questions", status_code=201)
    def questions_create(payload: QuestionInput, request: Request):
        with engine.begin() as connection:
            return success(create_question(connection, payload, request.state.user["id"]))

    @readers.get("/api/classes")
    def classes_index(request: Request):
        with engine.connect() as connection:
            return success(list_classes(connection, request.state.user))

    @administrators.get("/api/admin/classes/{class_id}")
    def admin_class_students(class_id: int, page: Page = 1):
        with engine.connect() as connection:
            return success(admin_queries.class_students(connection, class_id, page))

    @administrators.get("/api/admin/people")
    def admin_people(
        name: str = "", role: Literal["teacher", "student", "admin"] | None = None,
        class_id: int | None = None, page: Page = 1,
    ):
        with engine.connect() as connection:
            return success(admin_queries.people(connection, name, role, class_id, page))

    @administrators.get("/api/admin/classes/{class_id}/exams")
    def admin_class_exams(class_id: int, page: Page = 1):
        with engine.connect() as connection:
            return success(admin_queries.class_exams(connection, class_id, page))

    @administrators.get("/api/admin/classes/{class_id}/exams/{paper_id}/results")
    def admin_exam_results(class_id: int, paper_id: int, page: Page = 1):
        with engine.connect() as connection:
            return success(admin_queries.exam_results(connection, class_id, paper_id, page))

    @administrators.get("/api/admin/students/{student_id}")
    def admin_student(student_id: int):
        with engine.connect() as connection:
            student = admin_queries.student(connection, student_id)
            return success({"student": student, "report": reports.student_report(connection, student_id, clock())})

    @administrators.get("/api/admin/students/{student_id}/practice")
    def admin_practices(student_id: int, page: Page = 1):
        with engine.connect() as connection:
            return success(admin_queries.practices(connection, student_id, page))

    @administrators.get("/api/admin/students/{student_id}/review")
    def admin_reviews(student_id: int, page: Page = 1):
        with engine.connect() as connection:
            return success(admin_queries.reviews(connection, student_id, page))

    @writers.get("/api/teacher/exam-candidates")
    def paper_candidates(
        request: Request, page: Page = 1, paper_id: int | None = None, keyword: str = "",
        difficulty: Annotated[int | None, Query(ge=1, le=3)] = None,
    ):
        with engine.connect() as connection:
            return success(exams.candidate_questions(connection, request.state.user, paper_id, keyword, difficulty, page))

    @writers.get("/api/teacher/exams")
    def papers_index(request: Request, page: Page = 1):
        with engine.connect() as connection:
            return success(exams.paper_list(connection, request.state.user["id"], page))

    @writers.post("/api/teacher/exams", status_code=201)
    def papers_create(payload: PaperInput, request: Request):
        with engine.begin() as connection:
            return success(exams.create_paper(connection, request.state.user["id"], payload.name))

    @writers.get("/api/teacher/exams/{paper_id}")
    def papers_detail(paper_id: int, request: Request):
        with engine.connect() as connection:
            return success(exams.paper_detail(connection, paper_id, request.state.user["id"]))

    @writers.get("/api/teacher/exams/{paper_id}/review")
    def papers_review(paper_id: int, request: Request):
        with engine.connect() as connection:
            return success(exams.paper_review(connection, paper_id, request.state.user["id"]))

    @writers.put("/api/teacher/exams/{paper_id}/questions/{question_id}")
    def papers_add(paper_id: int, question_id: int, request: Request):
        with locked_write(engine) as connection:
            return success(exams.change_paper_question(connection, paper_id, request.state.user["id"], question_id, add=True))

    @writers.delete("/api/teacher/exams/{paper_id}/questions/{question_id}")
    def papers_remove(paper_id: int, question_id: int, request: Request):
        with locked_write(engine) as connection:
            return success(exams.change_paper_question(connection, paper_id, request.state.user["id"], question_id, add=False))

    @writers.get("/api/teacher/exams/{paper_id}/classes/{class_id}/publication")
    def papers_publication_preview(paper_id: int, class_id: int, request: Request):
        with engine.connect() as connection:
            return success(exams.publication_preview(connection, paper_id, class_id, request.state.user["id"]))

    @writers.post("/api/teacher/exams/{paper_id}/classes/{class_id}/publication")
    def papers_publish(paper_id: int, class_id: int, request: Request):
        with locked_write(engine) as connection:
            return success(exams.publish(connection, paper_id, class_id, request.state.user["id"]))

    @writers.get("/api/teacher/exams/{paper_id}/classes/{class_id}/results")
    def papers_results(paper_id: int, class_id: int, request: Request):
        with engine.connect() as connection:
            return success(exams.teacher_results(connection, paper_id, class_id, request.state.user["id"]))

    @writers.get("/api/teacher/students/{student_id}/mistakes")
    def teacher_mistakes(student_id: int, request: Request):
        with engine.connect() as connection:
            return success(exams.mistakes(connection, student_id, teacher_id=request.state.user["id"]))

    @students.get("/api/student/exams")
    def attempts_index(request: Request, page: Page = 1):
        with engine.connect() as connection:
            return success(exams.attempt_list(connection, request.state.user["id"], page))

    @students.post("/api/student/exams/{attempt_id}/start")
    def attempts_start(attempt_id: int, request: Request):
        with locked_write(engine) as connection:
            return success(exams.start(connection, attempt_id, request.state.user["id"]))

    @students.post("/api/student/exams/{attempt_id}/submit")
    def attempts_submit(attempt_id: int, payload: AnswersInput, request: Request):
        student_id = request.state.user["id"]
        with engine.connect() as connection:
            exams.in_progress_attempt(connection, attempt_id, student_id)
        with locked_write(engine, busy_timeout_ms=EXAM_WRITE_TIMEOUT_MS) as connection:
            exams.collect(connection, attempt_id, student_id, payload.answers)
        with locked_write(engine, busy_timeout_ms=EXAM_WRITE_TIMEOUT_MS) as connection:
            # 独立重试可能已先完成判分。
            if exams.attempt_status(connection, attempt_id, student_id) != "graded":
                review.grade_exam(connection, attempt_id, student_id)
        with engine.connect() as connection:
            return success(exams.student_result(connection, attempt_id, student_id))

    @students.post("/api/student/exams/{attempt_id}/retry-grading")
    async def attempts_retry(attempt_id: int, request: Request, payload: RetryInput | None = None):
        if payload is None and await request.body():
            raise HTTPException(422, "重试判分不接受作答内容")

        def retry():
            with locked_write(engine, busy_timeout_ms=EXAM_WRITE_TIMEOUT_MS) as connection:
                review.grade_exam(connection, attempt_id, request.state.user["id"])
            with engine.connect() as connection:
                return success(exams.student_result(connection, attempt_id, request.state.user["id"]))

        return await run_in_threadpool(retry)

    @students.get("/api/student/exams/{attempt_id}/result")
    def attempts_result(attempt_id: int, request: Request):
        with engine.connect() as connection:
            return success(exams.student_result(connection, attempt_id, request.state.user["id"]))

    @students.get("/api/student/mistakes")
    def student_mistakes(
        request: Request, source: Literal["exam", "review", "practice"] | None = None, queued: bool = False,
        page: Annotated[int | None, Query(ge=1, le=100000000)] = None,
    ):
        with engine.connect() as connection:
            return success(review.mistakes(connection, request.state.user["id"], source, queued, page))

    @students.get("/api/student/review")
    def review_due(request: Request, page: Page = 1):
        with engine.connect() as connection:
            return success(review.due_list(connection, request.state.user["id"], clock(), page))

    @students.get("/api/student/review/{question_id}")
    def review_question(question_id: int, request: Request):
        with engine.connect() as connection:
            return success(review.get_question(connection, request.state.user["id"], question_id))

    @students.post("/api/student/review/{question_id}")
    def review_submit(question_id: int, payload: AnswerInput, request: Request):
        with locked_write(engine) as connection:
            return success(review.submit(connection, request.state.user["id"], question_id, payload.answer, clock()))

    @students.post("/api/student/practice/next")
    def practice_next(request: Request, payload: practice.PracticeInput | None = None):
        payload = payload or practice.PracticeInput()
        with locked_write(engine) as connection:
            return success(practice.issue(
                connection, request.state.user["id"], payload.question_ids, recommended=payload.recommended,
            ))

    @students.post("/api/student/practice/{prompt_id}/submit")
    def practice_submit(prompt_id: int, payload: AnswerInput, request: Request):
        with locked_write(engine) as connection:
            return success(practice.submit(connection, request.state.user["id"], prompt_id, payload.answer, clock()))

    @students.get("/api/student/practice/{prompt_id}/result")
    def practice_result(prompt_id: int, request: Request):
        with engine.connect() as connection:
            return success(practice.result(connection, request.state.user["id"], prompt_id))

    @students.get("/api/student/report")
    @students.get("/api/student/report/{student_id}")
    def personal_report(request: Request, student_id: int | None = None):
        current_id = request.state.user["id"]
        if student_id is not None and student_id != current_id:
            raise HTTPException(403, "只能查看自己的学情")
        with engine.connect() as connection:
            return success(reports.student_report(connection, current_id, clock()))

    @writers.get("/api/teacher/classes/{class_id}/report")
    def classroom_report(
        class_id: int, request: Request, paper_id: int | None = None, view: Literal["exam", "knowledge"] = "exam",
        exams_page: Page = 1, participants_page: Page = 1, questions_page: Page = 1,
        points_page: Page = 1, students_page: Page = 1,
    ):
        with engine.connect() as connection:
            return success(reports.classroom_report(
                connection, request.state.user["id"], class_id, paper_id, view=view, exams_page=exams_page,
                participants_page=participants_page, questions_page=questions_page, points_page=points_page,
                students_page=students_page,
            ))

    @writers.get("/api/teacher/classes/{class_id}/students/{student_id}/report")
    def drill_down(class_id: int, student_id: int, request: Request):
        with engine.connect() as connection:
            return success(reports.teacher_student_report(connection, request.state.user["id"], class_id, student_id, clock()))

    @students.get("/api/student/weak-points")
    def student_weak_points(request: Request):
        with engine.connect() as connection:
            answers = learning_stats.personal_answers(request.state.user["id"])
            return success(learning_stats.weak_points(connection, answers))

    app.include_router(readers)
    app.include_router(administrators)
    app.include_router(writers)
    app.include_router(students)
    app.include_router(tutors)
    return app


app = create_app()
