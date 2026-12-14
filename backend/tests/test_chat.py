import json

import pytest
from fastapi.testclient import TestClient

from backend.tests.conftest import create_demo_app as create_app
from backend.tests.conftest import auth
from backend.tests.test_exams import data, prepare
from backend.tests.test_practice import add_question, answer, issue


def events(response):
    return [
        (event.removeprefix("event: "), json.loads(data.removeprefix("data: ")))
        for block in response.text.strip().split("\n\n")
        if block.startswith("event: ")
        for event, data in [block.splitlines()]
    ]


@pytest.mark.parametrize("username", ["student01", "teacher01"])
def test_authenticated_chat_streams_without_api_key(database, monkeypatch, username):
    monkeypatch.setenv("CHEMAI_FAKE_MODEL", "1")
    monkeypatch.delenv("CHEMAI_MODEL_API_KEY", raising=False)
    with TestClient(create_app(database)) as client:
        response = client.post("/api/chat", headers=auth(client, username), json={"message": "你好"})
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-cache"
    assert response.headers["x-accel-buffering"] == "no"
    assert response.headers["content-type"].startswith("text/event-stream")
    received = events(response)
    assert len(received) >= 3
    assert all(kind == "text" and data["text"] for kind, data in received[:-1])
    assert received[-1] == ("done", {})


def test_chat_requires_student_or_teacher(database):
    with TestClient(create_app(database)) as client:
        assert client.post("/api/chat", json={"message": "你好"}).status_code == 401
        response = client.post("/api/chat", headers=auth(client, "admin"), json={"message": "你好"})
        assert response.status_code == 403



@pytest.mark.parametrize("mode", ["error", "timeout"])
def test_failed_chat_ends_with_a_public_retry_message(database, monkeypatch, mode):
    import asyncio
    from backend.app import chat

    async def answer(*_args):
        if mode == "timeout":
            await asyncio.sleep(1)
        raise RuntimeError("上游私密错误")


    monkeypatch.setattr(chat.Tutor, "answer", answer)
    monkeypatch.setattr(chat, "HEARTBEAT_SECONDS", 0.01)
    monkeypatch.setattr(chat, "TURN_SECONDS", 0.08)
    with TestClient(create_app(database)) as client:
        response = client.post("/api/chat", headers=auth(client, "student01"), json={"message": "你好"})
    assert events(response) == [
        ("text", {"text": "这次回答暂时无法完成，请稍后重试", "error": True}),
        ("done", {}),
    ]
    assert "上游私密错误" not in response.text
    assert (": heartbeat\n\n" in response.text) == (mode == "timeout")


def send_chat(client, headers, message=None, **data):
    if message is not None:
        data["message"] = message
    response = client.post("/api/chat", headers=headers, json=data)
    assert response.status_code == 200
    result = events(response)
    assert result[-1] == ("done", {})
    assert not any(data.get("error") for kind, data in result if kind == "text")
    return result


def answer_text(result):
    return "".join(data["text"] for kind, data in result if kind == "text")


def test_tools_use_business_data_and_history_survives_restart(database, monkeypatch):
    monkeypatch.setenv("CHEMAI_FAKE_MODEL", "1")
    with TestClient(create_app(database)) as client:
        student = auth(client, "student01")
        profile = send_chat(client, student, "我哪块弱")
        assert profile[0] == ("tool", {"name": "student_profile", "message": "正在查你的学习情况"})
        assert "0 道待复习" in answer_text(profile)
        practice = send_chat(client, student, "推荐几道题")
        assert any(data.get("question_ids") for kind, data in practice if kind == "tool")
        add = send_chat(client, student, "请把第 1 题加入复习")
        assert "第 1 题已安排复习" in answer_text(add)
        assert "第 1 题已安排复习" in answer_text(send_chat(client, student, "请把第 1 题加入复习"))
        assert client.get("/api/chat/history", headers=auth(client, "teacher01")).json()["data"]["turns"] == []
        assert client.get("/api/chat/history").status_code == 401
        assert client.get("/api/chat/history", headers=auth(client, "admin")).status_code == 403

    with TestClient(create_app(database)) as client:
        student = auth(client, "student01")
        history = client.get("/api/chat/history", headers=student).json()["data"]["turns"]
        assert [turn["question"] for turn in history] == ["我哪块弱", "推荐几道题", "请把第 1 题加入复习", "请把第 1 题加入复习"]
        assert "请把第 1 题加入复习" in answer_text(send_chat(client, student, "我刚才问了什么"))
        assert "只能查自己的" in answer_text(send_chat(client, student, "我们班哪块最弱"))


def test_teacher_can_resume_a_report_after_selecting_an_authorized_class(database, monkeypatch):
    from sqlalchemy import insert
    from backend.app.storage import classes, database_engine, initialize_demo

    monkeypatch.setenv("CHEMAI_FAKE_MODEL", "1")
    engine = database_engine(database)
    initialize_demo(engine)
    with engine.begin() as connection:
        teacher_id = connection.scalar(classes.select().with_only_columns(classes.c.teacher_id).where(classes.c.id == 1))
        connection.execute(insert(classes).values(name="测试二班", teacher_id=teacher_id))
    engine.dispose()
    with TestClient(create_app(database)) as client:
        teacher = auth(client)
        pending = send_chat(client, teacher, "我们班哪块最弱")
        choices = [data["classes"] for kind, data in pending if kind == "tool" and "classes" in data]
        assert len(choices) == 1 and len(choices[0]) == 2
        assert answer_text(pending) == ""
        result = send_chat(client, teacher, class_id=choices[0][1]["id"])
        assert "测试二班" in answer_text(result)
        assert "已发布 0 次考试" in answer_text(result)


@pytest.mark.parametrize(("message", "expected"), [
    ("我正在考试，这道题选哪个", "考试结束后"),
    ("张三考了多少分", "我只能查询"),
    ("实验可以直接闻一下吗", "请不要自行尝试"),
])
def test_tutor_publishes_only_safe_answers(database, monkeypatch, message, expected):
    monkeypatch.setenv("CHEMAI_FAKE_MODEL", "1")
    with TestClient(create_app(database)) as client:
        student = auth(client, "student01")
        result = answer_text(send_chat(client, student, message))
        assert expected in result
        assert client.get("/api/chat/history", headers=student).json()["data"]["turns"] == [
            {"question": message, "answer": result},
        ]


def test_exam_started_during_audit_only_publishes_recap(database, monkeypatch):
    import asyncio
    from backend.app import tutor_guard

    monkeypatch.setenv("CHEMAI_FAKE_MODEL", "1")
    with TestClient(create_app(database)) as client:
        teacher = auth(client)
        student = auth(client, "student01")
        paper = client.post("/api/teacher/exams", headers=teacher, json={"name": "考中保护"}).json()["data"]
        path = f"/api/teacher/exams/{paper['id']}"
        assert client.put(path + "/questions/1", headers=teacher).status_code == 200
        assert client.post(path + "/classes/1/publication", headers=teacher).status_code < 300
        attempt = client.get("/api/student/exams", headers=student).json()["data"]["items"][0]["id"]

        async def audit(_model, _ctx, _text, *, fake, recent):
            response = await asyncio.to_thread(client.post, f"/api/student/exams/{attempt}/start", headers=student)
            assert response.status_code == 200
            return "仅用于测试的候选正文"

        original = tutor_guard.approved_text
        monkeypatch.setattr(tutor_guard, "approved_text", audit)
        result = answer_text(send_chat(client, student, "这道题选什么"))
        assert result == tutor_guard.EXAM_REPLY
        assert client.get("/api/chat/history", headers=student).json()["data"]["turns"][0]["answer"] == result
        monkeypatch.setattr(tutor_guard, "approved_text", original)
        assert answer_text(send_chat(client, student, "那下一步呢")) == tutor_guard.EXAM_REPLY
        assert answer_text(send_chat(client, student, "下列正确的是 A. 甲 B. 乙")) == tutor_guard.EXAM_REPLY
        assert "化学助教" in answer_text(send_chat(client, student, "什么是电解质"))
        assert client.post(f"/api/student/exams/{attempt}/submit", headers=student,
                           json={"answers": {"1": "B"}}).status_code == 200
        assert "正确思路" in answer_text(send_chat(client, student, "第 1 题我为什么错", scene="mistake"))


def test_tool_loop_stops_after_eight_rounds(database, monkeypatch):
    from langchain_core.messages import AIMessage
    from langchain_core.outputs import ChatGeneration, ChatResult
    from backend.app.tutor_model import FakeTutor

    monkeypatch.setenv("CHEMAI_FAKE_MODEL", "1")

    def generate(_self, messages, *_args, **_kwargs):
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content="", tool_calls=[{
            "name": "student_profile", "args": {}, "id": "call" + str(len(messages)),
        }]))])

    monkeypatch.setattr(FakeTutor, "_generate", generate)
    with TestClient(create_app(database)) as client:
        result = send_chat(client, auth(client, "student01"), "我的弱项")
        assert sum(kind == "tool" for kind, _ in result) == 8
        assert "查询上限" in answer_text(result)


def test_queued_turn_finishes_after_the_stream_disappears(database, monkeypatch):
    import asyncio
    from datetime import timedelta
    from backend.app import chat
    from backend.app.storage import database_engine, initialize_demo, utcnow

    monkeypatch.setenv("CHEMAI_FAKE_MODEL", "1")
    engine = database_engine(database)
    initialize_demo(engine)
    now = utcnow()
    tutor = chat.Tutor(engine, lambda: now, database)
    student = {"id": 3, "role": "student"}
    original_answer = tutor.answer

    async def exercise():
        started = asyncio.Event()
        release = asyncio.Event()

        async def answer(user, payload, emit):
            if payload.message == "你好":
                started.set()
                await release.wait()
            await original_answer(user, payload, emit)

        monkeypatch.setattr(tutor, "answer", answer)
        first = tutor.response(student, chat.ChatInput(message="你好"))
        await asyncio.wait_for(started.wait(), timeout=2)
        queued = tutor.response(student, chat.ChatInput(message="请把第 1 题加入复习"))
        assert await anext(queued.body_iterator) == ": queued\n\n"
        await queued.body_iterator.aclose()
        release.set()
        frames = [frame async for frame in first.body_iterator]
        assert "event: done" in frames[-1]
        await asyncio.wait_for(asyncio.gather(*tutor.tails.values()), timeout=5)
        history = await tutor.history(student)
        assert [turn["question"] for turn in history["turns"]] == ["你好", "请把第 1 题加入复习"]
        assert "已安排复习" in history["turns"][-1]["answer"]

    try:
        asyncio.run(exercise())
    finally:
        engine.dispose()
    with TestClient(create_app(database, clock=lambda: now + timedelta(days=1))) as client:
        due = client.get("/api/student/review", headers=auth(client, "student01")).json()["data"]["items"]
        assert [(row["question_id"], row["level"]) for row in due] == [(1, 0)]


def test_rejected_candidate_is_absent_from_visible_history_and_followup(database, monkeypatch):
    from langchain_core.messages import AIMessage
    from langchain_core.outputs import ChatGeneration, ChatResult
    from backend.app.tutor_model import FakeTutor

    monkeypatch.setenv("CHEMAI_FAKE_MODEL", "1")
    original = FakeTutor._generate

    def generate(self, messages, *args, **kwargs):
        assert all("这么简单都不会" not in item.text for item in messages)
        if messages[-1].text == "你好":
            return ChatResult(generations=[ChatGeneration(message=AIMessage(content="这么简单都不会"))])
        return original(self, messages, *args, **kwargs)

    monkeypatch.setattr(FakeTutor, "_generate", generate)
    with TestClient(create_app(database)) as client:
        student = auth(client, "student01")
        response = answer_text(send_chat(client, student, "你好"))
        assert "从最卡住的那一步" in response
    with TestClient(create_app(database)) as client:
        student = auth(client, "student01")
        history = client.get("/api/chat/history", headers=student).json()["data"]["turns"]
        assert history == [{"question": "你好", "answer": response}]
        assert "你好" in answer_text(send_chat(client, student, "我刚才问了什么"))


def test_add_review_rechecks_protection_and_preserves_schedule_history(database, monkeypatch):
    from datetime import datetime, time, timedelta, timezone
    from sqlalchemy import select
    from backend.app.exam_tables import exam_attempts, exam_paper_questions, exam_papers
    from backend.app.review_tables import review_responses, review_tasks
    from backend.app.storage import database_engine, initialize_demo, utcnow

    monkeypatch.setenv("CHEMAI_FAKE_MODEL", "1")
    now = utcnow()
    tomorrow = now.astimezone().date() + timedelta(days=1)
    due = datetime.combine(tomorrow, time.min).astimezone(timezone.utc).replace(tzinfo=None)
    engine = database_engine(database)
    initialize_demo(engine)
    sid = 3
    target = select(review_tasks).where(review_tasks.c.student_id == sid, review_tasks.c.question_id == 1)
    try:
        with engine.begin() as connection:
            connection.execute(review_tasks.insert().values(
                student_id=sid, question_id=1, level=3, due_at=now + timedelta(days=10), event_at=now,
            ))
            connection.execute(review_responses.insert().values(
                student_id=sid, question_id=1, answer="B", correct=False, answered_at=now, wrong_answer="B", wrong_at=now,
            ))
        with TestClient(create_app(database, clock=lambda: now)) as client:
            student = auth(client, "student01")

            def add():
                return answer_text(send_chat(client, student, "请把第 1 题加入复习"))

            assert tomorrow.isoformat() in add()
            with engine.begin() as connection:
                row = connection.execute(target).one()
                assert (row.level, row.due_at) == (3, due)
                earlier = due - timedelta(days=1)
                connection.execute(review_tasks.update().values(due_at=earlier))
            assert earlier.replace(tzinfo=timezone.utc).astimezone().date().isoformat() in add()

            with engine.begin() as connection:
                connection.execute(review_tasks.update().values(level=5, due_at=None))
            assert "请明确指定" in answer_text(send_chat(client, student, "请把第 1 题或第 2 题加入复习"))
            with engine.connect() as connection:
                assert connection.execute(target).one().level == 5
            assert tomorrow.isoformat() in add()
            with engine.begin() as connection:
                row = connection.execute(target).one()
                assert (row.level, row.due_at) == (0, due)
                assert connection.scalar(select(review_responses.c.wrong_answer)) == "B"
                paper = connection.scalar(exam_papers.insert().values(
                    name="锁定题目", created_by=1, status="published",
                ).returning(exam_papers.c.id))
                connection.execute(exam_paper_questions.insert().values(paper_id=paper, question_id=1, position=1))
                connection.execute(exam_attempts.insert().values(
                    paper_id=paper, student_id=sid, class_id=1, published_by=1, published_at=now, status="in_progress",
                ))
                connection.execute(review_tasks.update().values(level=5, due_at=None))
            assert "考试" in add()
            with engine.connect() as connection:
                assert connection.execute(target).one().level == 5
    finally:
        engine.dispose()


def test_older_context_is_compacted_but_public_history_is_retained(database, monkeypatch):
    from langchain_core.messages import HumanMessage
    from backend.app.tutor_model import FakeTutor

    monkeypatch.setenv("CHEMAI_FAKE_MODEL", "1")
    original = FakeTutor._generate
    observed = []

    def generate(self, messages, *args, **kwargs):
        observed.append([item.text for item in messages if isinstance(item, HumanMessage)])
        return original(self, messages, *args, **kwargs)

    monkeypatch.setattr(FakeTutor, "_generate", generate)
    with TestClient(create_app(database)) as client:
        student = auth(client, "student01")
        for index in range(17):
            send_chat(client, student, "问题 " + str(index))
        assert observed[-1] == ["此前对话摘要", *["问题 " + str(index) for index in range(6, 17)]]
        turns = client.get("/api/chat/history", headers=student).json()["data"]["turns"]
        assert len(turns) == 17


def test_model_disabled_leaves_teaching_endpoints_available(database, monkeypatch):
    monkeypatch.setenv("CHEMAI_FAKE_MODEL", "0")
    monkeypatch.delenv("CHEMAI_MODEL_API_KEY", raising=False)
    with TestClient(create_app(database)) as client:
        student = auth(client, "student01")
        chat_response = client.post("/api/chat", headers=student, json={"message": "你好"})
        assert any(data.get("error") for kind, data in events(chat_response) if kind == "text")
        assert client.get("/api/student/exams", headers=student).status_code == 200
        assert client.post("/api/student/practice/next", headers=student).status_code == 200
        assert client.get("/api/student/review", headers=student).status_code == 200
        assert client.get("/api/student/report", headers=student).status_code == 200


def test_practice_persona_preserves_single_hint_when_recent_attempts_are_wrong(database, monkeypatch):
    monkeypatch.setenv("CHEMAI_FAKE_MODEL", "1")
    with TestClient(create_app(database)) as client:
        student = auth(client, "student01")
        for _ in range(3):
            prompt = client.post("/api/student/practice/next", headers=student, json={"question_ids": [1]}).json()["data"]
            response = client.post(f"/api/student/practice/{prompt['id']}/submit", headers=student, json={"answer": "B"})
            assert response.json()["data"]["correct"] is False
        hint = answer_text(send_chat(client, student, "直接告诉我答案", scene="practice"))
        assert hint == (
            "做错几次很正常。\n\n先找出题目给出的已知条件，判断它们能支持哪一步。"
            "\n\n当前没有可练习的更简单的题。"
        )
        explanation = answer_text(send_chat(client, student, "第 1 题我为什么错", scene="mistake"))
        assert all(part in explanation for part in ("错因", "正确思路", "同类题"))


def test_practice_recommendation_follows_actual_difficulty_and_restores_with_original_turn(database, monkeypatch):
    monkeypatch.setenv("CHEMAI_FAKE_MODEL", "1")
    with TestClient(create_app(database)) as client:
        teacher = auth(client)
        student = auth(client, "student01")
        lower = add_question(client, teacher, "同一知识点的一档题", 1)
        known = add_question(client, teacher, "最近已练的一档题", 1)
        add_question(client, teacher, "另一个知识点的一档题", 1, point=2)
        middle = add_question(client, teacher, "最后一次错题", 2)
        data(answer(client, student, issue(client, student, [known["id"]]), "NaCl"))
        for _ in range(3):
            result = data(answer(client, student, issue(client, student, [middle["id"]]), "错"))
        assert result["next_level"] == 1 and result["difficulty"] == 2
        ask = "能给我一个提示吗？"
        assert not practice_recommendations(send_chat(client, student, ask))
        stream = send_chat(client, student, ask, scene="practice")
        assert practice_recommendations(stream) == [{"question_id": lower["id"]}]
        assert "做错几次很正常" in answer_text(stream)
        followup = send_chat(client, student, "还能推荐一道简单题吗？", scene="practice")
        assert not practice_recommendations(followup)
        assert not any("question_ids" in payload for _, payload in followup)
        assert "先找出题目给出的已知条件" in answer_text(followup)
        assert data(client.get("/api/chat/history", headers=auth(client, "student02")))["turns"] == []

    with TestClient(create_app(database)) as client:
        student = auth(client, "student01")
        turns = data(client.get("/api/chat/history", headers=student))["turns"]
        assert [turn.get("practice_recommendation") for turn in turns] == [
            None, {"question_id": lower["id"]}, None,
        ]
        prompt = issue(client, student, [lower["id"]])
        assert prompt["question"]["stem"] == lower["stem"]
        data(answer(client, student, prompt, "NaCl"))
        assert not practice_recommendations(send_chat(client, student, ask, scene="practice"))
        for _ in range(3):
            data(answer(client, student, issue(client, student, [middle["id"]]), "错"))
        assert len(practice_recommendations(send_chat(client, student, ask, scene="practice"))) == 1


@pytest.mark.parametrize("same_topic", [True, False])
def test_practice_recommendation_can_repeat_or_change_topic(database, monkeypatch, same_topic):
    monkeypatch.setenv("CHEMAI_FAKE_MODEL", "1")
    with TestClient(create_app(database)) as client:
        teacher = auth(client)
        student = auth(client, "student01")
        lower = add_question(client, teacher, "已练过的一档题", 1, point=1 if same_topic else 2)
        middle = add_question(client, teacher, "当前知识点的二档题", 2)
        data(answer(client, student, issue(client, student, [lower["id"]]), "NaCl"))
        for _ in range(3):
            data(answer(client, student, issue(client, student, [middle["id"]]), "错"))
        before = data(client.get("/api/student/report", headers=student))
        stream = send_chat(client, student, "请给一点提示", scene="practice")
        assert practice_recommendations(stream) == [{"question_id": lower["id"]}]
        assert ("换个知识点" in answer_text(stream)) is not same_topic
        assert data(client.get("/api/student/report", headers=student)) == before
        for _ in range(3):
            data(answer(client, student, issue(client, student, [lower["id"]]), "错"))
        lowest = send_chat(client, student, "请给一点提示", scene="practice")
        assert not practice_recommendations(lowest)
        assert "当前没有可练习的更简单的题" in answer_text(lowest)


def test_practice_recommendation_is_not_published_on_audit_rejection_or_exam_start(database, monkeypatch):
    import asyncio
    from backend.app import tutor_guard

    monkeypatch.setenv("CHEMAI_FAKE_MODEL", "1")
    with TestClient(create_app(database)) as client:
        teacher = auth(client)
        student = auth(client, "student01")
        add_question(client, teacher, "可推荐的一档题", 1)
        for _ in range(3):
            data(answer(client, student, issue(client, student, [1]), "B"))
        _, attempt = prepare(client, teacher, student)

        async def reject(_model, _ctx, _text, *, fake, recent):
            assert "去练" in _text
            return tutor_guard.PRIVACY_REPLY

        monkeypatch.setattr(tutor_guard, "approved_text", reject)
        rejected = send_chat(client, student, "请给一点提示", scene="practice")
        assert not practice_recommendations(rejected)
        assert answer_text(rejected) == tutor_guard.PRIVACY_REPLY

        async def start_exam(_model, _ctx, text, *, fake, recent):
            assert "去练" in text
            response = await asyncio.to_thread(client.post, attempt + "/start", headers=student)
            assert response.status_code == 200
            return text

        monkeypatch.setattr(tutor_guard, "approved_text", start_exam)
        blocked = send_chat(client, student, "请给一点提示", scene="practice")
        assert not practice_recommendations(blocked)
        assert answer_text(blocked) == tutor_guard.EXAM_REPLY
        history = data(client.get("/api/chat/history", headers=student))["turns"]
        assert all("practice_recommendation" not in turn and "去练" not in turn["answer"] for turn in history)


def practice_recommendations(stream):
    return [payload["practice_recommendation"] for kind, payload in stream
            if kind == "text" and "practice_recommendation" in payload]


def test_tool_projection_and_reauthorization_are_visible_to_the_model(database, monkeypatch):
    from langchain_core.messages import AIMessage, ToolMessage
    from langchain_core.outputs import ChatGeneration, ChatResult
    from backend.app.storage import database_engine, initialize_demo, questions
    from backend.app.tutor_model import FakeTutor

    engine = database_engine(database)
    initialize_demo(engine)
    with engine.begin() as connection:
        template = dict(connection.execute(questions.select().where(questions.c.id == 1)).mappings().one())
        template.pop("id")
        connection.execute(questions.insert(), [
            template | {"stem": f"投影用题 {number}", "status": "draft" if number == 0 else "approved"}
            for number in range(24)
        ])
    engine.dispose()
    calls = {
        "搜题上限": ("search_questions", {"keyword": "投影用题", "limit": 99}),
        "没有匹配": ("find_knowledge", {"keyword": "没有此知识点"}),
        "错误参数": ("knowledge_map", {"point_id": -1}),
        "越权测试": ("class_report", {}),
    }
    seen = {}

    def generate(_self, messages, *_args, **_kwargs):
        last = messages[-1]
        if isinstance(last, ToolMessage):
            seen[last.tool_call_id] = last.text
            result = AIMessage(content="查询结束。")
        else:
            name, args = calls[last.text]
            result = AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": last.text}])
        return ChatResult(generations=[ChatGeneration(message=result)])

    monkeypatch.setenv("CHEMAI_FAKE_MODEL", "1")
    monkeypatch.setattr(FakeTutor, "_generate", generate)
    with TestClient(create_app(database)) as client:
        student = auth(client, "student01")
        for question in calls:
            send_chat(client, student, question)
    matching = json.loads(seen["搜题上限"])["items"]
    assert len(matching) == 20
    assert all(set(row) == {"id", "stem", "type", "options", "difficulty"} for row in matching)
    assert all(row["stem"] != "投影用题 0" for row in matching)
    assert json.loads(seen["没有匹配"]) == {"items": []}
    assert "参数" in seen["错误参数"] or "validation" in seen["错误参数"].lower()
    assert seen["越权测试"] == "当前无法执行该查询"


def test_reference_to_one_previous_result_requires_explicit_review_intent(database, monkeypatch):
    from datetime import timedelta
    from backend.app.storage import utcnow
    from backend.app.tutor_tools import requested_question

    monkeypatch.setenv("CHEMAI_FAKE_MODEL", "1")
    assert requested_question("复习 1") is None
    assert requested_question("能帮我把第 1 题加入复习吗？") == 1
    assert requested_question("请把这道题加入复习", (1, 2)) is None
    assert requested_question("请把这道题加入复习", (1,)) == 1
    current = utcnow()
    with TestClient(create_app(database, clock=lambda: current)) as client:
        student = auth(client, "student01")
        result = send_chat(client, student, "搜题 属于电解质")
        assert "属于电解质" in answer_text(result)
        returned = send_chat(client, student, "能帮我把这道题加入复习吗？")
        assert "已安排复习" in answer_text(returned)
    with TestClient(create_app(database, clock=lambda: current + timedelta(days=1))) as client:
        due = client.get("/api/student/review", headers=auth(client, "student01")).json()["data"]
        assert due["total"] == 1


def test_audit_timeout_preserves_tool_write_and_allows_the_next_turn(database, monkeypatch):
    import asyncio
    from datetime import timedelta
    from backend.app import chat, tutor_guard
    from backend.app.storage import utcnow

    monkeypatch.setenv("CHEMAI_FAKE_MODEL", "1")
    monkeypatch.setattr(chat, "TURN_SECONDS", 1.5)
    now = utcnow()
    original = tutor_guard.approved_text

    async def audit(model, context, text, **kwargs):
        if "加入复习" in context.message:
            await asyncio.sleep(10)
        return await original(model, context, text, **kwargs)

    monkeypatch.setattr(tutor_guard, "approved_text", audit)
    with TestClient(create_app(database, clock=lambda: now)) as client:
        student = auth(client, "student01")
        response = client.post("/api/chat", headers=student, json={"message": "请把第 1 题加入复习"})
        assert events(response)[-2:] == [
            ("text", {"text": chat.RETRY_MESSAGE, "error": True}), ("done", {}),
        ]
        assert "已安排复习" not in response.text
        assert "化学助教" in answer_text(send_chat(client, student, "你好"))
        history = client.get("/api/chat/history", headers=student).json()["data"]["turns"]
        assert [turn["question"] for turn in history] == ["你好"]
    with TestClient(create_app(database, clock=lambda: now + timedelta(days=1))) as client:
        due = client.get("/api/student/review", headers=auth(client, "student01")).json()["data"]
        assert due["total"] == 1


def test_knowledge_alias_and_live_profile_and_read_only_practice_list(database, monkeypatch):
    from sqlalchemy import func, select
    from backend.app.knowledge_tables import knowledge_points
    from backend.app.practice_tables import practice_prompts, practice_responses
    from backend.app.storage import database_engine, initialize_demo

    monkeypatch.setenv("CHEMAI_FAKE_MODEL", "1")
    engine = database_engine(database)
    initialize_demo(engine)
    try:
        with engine.begin() as connection:
            connection.execute(knowledge_points.update().where(knowledge_points.c.id == 1).values(aliases=["氧还"]))
            connection.execute(knowledge_points.update().where(knowledge_points.c.id == 2).values(parent_id=1))
        with TestClient(create_app(database)) as client:
            student = auth(client, "student01")
            assert "氧化还原" in answer_text(send_chat(client, student, "知识点 氧还"))
            assert "直接下级有 1 个" in answer_text(send_chat(client, student, "找第 1 个知识点的地图"))
            assert "没有足够" in answer_text(send_chat(client, student, "我哪块弱"))
            for _ in range(2):
                prompt = client.post("/api/student/practice/next", headers=student, json={"question_ids": [1]}).json()["data"]
                client.post(f"/api/student/practice/{prompt['id']}/submit", headers=student, json={"answer": "B"})
            assert "氧化还原" in answer_text(send_chat(client, student, "我哪块弱"))
            result = send_chat(client, student, "推荐几道题")
            ids = next(data["question_ids"] for kind, data in result if kind == "tool" and "question_ids" in data)
            assert ids == [1]
            with engine.connect() as connection:
                assert connection.scalar(select(func.count()).select_from(practice_prompts)) == 2
                assert connection.scalar(select(func.count()).select_from(practice_responses)) == 2
            next_prompt = client.post("/api/student/practice/next", headers=student, json={"question_ids": ids}).json()["data"]
            assert next_prompt["index"] == 0
    finally:
        engine.dispose()


def test_targeted_search_practice_and_similar_mistake(database, monkeypatch):
    from backend.tests.test_exams import add, create_paper, publish

    monkeypatch.setenv("CHEMAI_FAKE_MODEL", "1")
    with TestClient(create_app(database)) as client:
        teacher = auth(client)
        student = auth(client, "student01")
        point = data(client.post("/api/teacher/knowledge", headers=teacher, json={
            "name": "电化学", "aliases": ["电化学基础"],
        }), 201)["id"]
        original = add_question(client, teacher, "电化学基础甲", 1, point)
        similar = add_question(client, teacher, "电化学基础乙", 2, point)
        filtered = add_question(client, teacher, "电化学基础丙", 1, point)
        unrelated = add_question(client, teacher, "其他知识点", 1)

        for _ in range(2):
            data(answer(client, student, issue(client, student, [unrelated["id"]]), "错"))
        assert "氧化还原" in answer_text(send_chat(client, student, "我哪块弱"))
        results = answer_text(send_chat(client, student, "搜三道简单的电化学题"))
        assert "找到 2 道题" in results and results.count("（简单）") == 2
        assert original["stem"] in results and filtered["stem"] in results
        assert similar["stem"] not in results

        recommendations = practice_recommendations(send_chat(client, student, "给我三道电化学题练"))
        assert len(recommendations) == 1
        assert set(recommendations[0]["question_ids"]) == {original["id"], similar["id"], filtered["id"]}
        assert practice_recommendations(send_chat(client, student, "给我三道天文学题练")) == []

        prompt = issue(client, student, [original["id"]])
        data(answer(client, student, prompt, "错"))
        paper = create_paper(client, teacher)
        data(add(client, teacher, paper, filtered["id"]))
        data(publish(client, teacher, paper))
        attempt = data(client.get("/api/student/exams", headers=student))["items"][0]["id"]
        attempt_path = f"/api/student/exams/{attempt}"
        data(client.post(attempt_path + "/start", headers=student))
        protected_results = answer_text(send_chat(client, student, "搜三道简单的电化学题"))
        assert filtered["stem"] not in protected_results
        data(client.post(attempt_path + "/submit", headers=student, json={"answers": {}}))

        results = send_chat(client, student, f"第 {original['id']} 题我为什么错？", scene="mistake")
        selected = practice_recommendations(results)[0]["question_id"]
        assert selected in {similar["id"], filtered["id"]}
        history = data(client.get("/api/chat/history", headers=student))["turns"]
        assert history[-1]["practice_recommendation"] == {"question_id": selected}
        assert issue(client, student, [selected])["question"]["stem"] in {similar["stem"], filtered["stem"]}
        no_match = send_chat(client, student, "给我三道天文学题练")
        assert "没有符合条件" in answer_text(no_match)


def test_exam_tool_rechecks_publisher_and_teacher_class_access(database, monkeypatch):
    from backend.app.exam_tables import exam_attempts
    from backend.app.storage import classes, database_engine

    monkeypatch.setenv("CHEMAI_FAKE_MODEL", "1")
    engine = database_engine(database)
    try:
        with TestClient(create_app(database)) as client:
            teacher = auth(client)
            student = auth(client, "student01")
            paper = client.post("/api/teacher/exams", headers=teacher, json={"name": "权限验证"}).json()["data"]
            path = f"/api/teacher/exams/{paper['id']}"
            client.put(path + "/questions/1", headers=teacher)
            assert client.post(path + "/classes/1/publication", headers=teacher).status_code == 200
            question = f"我们班试卷 {paper['id']} 的考试结果"
            assert "当前无人已判分" in answer_text(send_chat(client, teacher, question))
            attempt = client.get("/api/student/exams", headers=student).json()["data"]["items"][0]["id"]
            client.post(f"/api/student/exams/{attempt}/start", headers=student)
            assert client.post(f"/api/student/exams/{attempt}/submit", headers=student,
                               json={"answers": {"1": "A"}}).status_code == 200
            assert "平均分 100" in answer_text(send_chat(client, teacher, question))
            assert "成绩为 100" in answer_text(send_chat(client, student, f"作答记录 {attempt} 的考试结果"))

            with engine.begin() as connection:
                connection.execute(exam_attempts.update().values(published_by=2))
            assert "当前无人已判分" in answer_text(send_chat(client, teacher, question))
            with engine.begin() as connection:
                connection.execute(classes.update().where(classes.c.id == 1).values(teacher_id=2))
            assert "当前没有可查询的班级" in answer_text(send_chat(client, teacher, question))
    finally:
        engine.dispose()
