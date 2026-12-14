from fastapi.testclient import TestClient

from backend.tests.conftest import create_demo_app as create_app
from backend.app.storage import database_engine, migrate, seed_accounts
from backend.tests.conftest import auth
from backend.tests.test_chat import send_chat


def test_teacher_can_rename_and_delete_tasks_without_removing_saved_papers(database, monkeypatch):
    monkeypatch.setenv("CHEMAI_FAKE_MODEL", "1")
    with TestClient(create_app(database)) as client:
        teacher = auth(client, "teacher01")
        student = auth(client, "student01")
        path = "/api/teacher/tasks"
        legacy = client.get(path, headers=teacher).json()["data"][0]["id"]
        task = client.post(path, headers=teacher, json={}).json()["data"]["id"]
        task_path = f"{path}/{task}"
        paper = client.post("/api/teacher/exams", headers=teacher, json={"name": "已保存试卷"}).json()["data"]["id"]
        assert client.patch(task_path, headers=teacher, json={"view": "exams", "paper_id": paper}).status_code == 200
        assert client.patch(task_path + "/title", headers=teacher, json={"title": " "}).status_code == 422
        assert client.patch(task_path + "/title", headers=student, json={"title": "越权"}).status_code == 403
        assert client.patch(task_path + "/title", headers=teacher, json={"title": " 新任务 "}).status_code == 200
        send_chat(client, teacher, "首条消息不改写手动标题", task_id=task)
        assert client.get(task_path, headers=teacher).json()["data"]["title"] == "新任务"
        assert client.delete(task_path, headers=student).status_code == 403
        assert client.delete(task_path, headers=teacher).status_code == 200
        assert client.get(task_path, headers=teacher).status_code == 404
        assert client.get("/api/chat/history", headers=teacher, params={"task_id": task}).status_code == 404
        assert client.get(f"/api/teacher/exams/{paper}", headers=teacher).status_code == 200
        assert client.delete(f"{path}/{legacy}", headers=teacher).status_code == 200
        assert client.get(path, headers=teacher).json()["data"] == []
        assert client.get("/api/chat/history", headers=teacher).status_code == 404


def test_teacher_workspace_preserves_and_isolates_conversations(database, monkeypatch):
    monkeypatch.setenv("CHEMAI_FAKE_MODEL", "1")
    engine = database_engine(database)
    with engine.begin() as connection:
        migrate(connection, "09_adaptive_practice")
        seed_accounts(connection)
    engine.dispose()
    with TestClient(create_app(database)) as client:
        teacher = auth(client, "teacher01")
        send_chat(client, teacher, "原有对话")
        tasks = client.get("/api/teacher/tasks", headers=teacher).json()["data"]
        legacy = tasks[0]["id"]
        endpoint = "/api/teacher/tasks"
        a = client.post(endpoint, headers=teacher, json={}).json()["data"]["id"]
        b = client.post(endpoint, headers=teacher, json={}).json()["data"]["id"]
        send_chat(client, teacher, "任务甲", task_id=a)
        send_chat(client, teacher, "任务乙", task_id=b)
        assert client.get(endpoint, headers=auth(client, "student01")).status_code == 403
        assert client.post("/api/chat", headers=auth(client, "student01"),
                           json={"message": "你好", "task_id": a}).status_code == 403
        assert client.get("/api/chat/history", headers=teacher, params={"task_id": "unknown"}).status_code == 404

    with TestClient(create_app(database)) as client:
        teacher = auth(client, "teacher01")
        for task_id, expected in [(legacy, "原有对话"), (a, "任务甲"), (b, "任务乙")]:
            response = client.get("/api/chat/history", headers=teacher, params={"task_id": task_id})
            assert [turn["question"] for turn in response.json()["data"]["turns"]] == [expected]


def test_teacher_proposals_are_audited_and_require_confirmation(database, monkeypatch):
    monkeypatch.setenv("CHEMAI_FAKE_MODEL", "1")
    with TestClient(create_app(database)) as client:
        teacher = auth(client, "teacher01")
        task = client.post("/api/teacher/tasks", headers=teacher, json={}).json()["data"]["id"]
        endpoint = f"/api/teacher/tasks/{task}"
        generated = send_chat(client, teacher, "出两道氧化还原单选题", task_id=task)
        proposal = next(data for kind, data in generated if kind == "proposal")
        assert len(proposal["payload"]["questions"]) == 2
        assert client.get(endpoint, headers=teacher).json()["data"]["proposals"][0]["id"] == proposal["id"]
        route = endpoint + f"/proposals/{proposal['id']}/save"
        questions = "/api/questions?status=draft&page=1"
        before = client.get(questions, headers=teacher).json()["data"]["total"]
        assert client.post(route, json={"version": 1, "selected": [0, 99]}, headers=teacher).status_code == 400
        assert client.get(questions, headers=teacher).json()["data"]["total"] == before
        saved = client.post(route, json={"version": 1, "selected": [0]}, headers=teacher).json()["data"]
        assert len(saved["question_ids"]) == 1
        assert client.post(route, json={"version": 1, "selected": [0]}, headers=teacher).json()["data"] == saved
        assert client.get(questions, headers=teacher).json()["data"]["total"] == before + 1
        refused = send_chat(client, teacher, "出两道包含危险实验操作的单选题", task_id=task)
        assert "proposal" not in {kind for kind, _ in refused}


def test_proposed_paper_reports_shortage_and_stale_paper_is_preserved(database, monkeypatch):
    monkeypatch.setenv("CHEMAI_FAKE_MODEL", "1")
    with TestClient(create_app(database)) as client:
        teacher = auth(client, "teacher01")
        task = client.post("/api/teacher/tasks", headers=teacher, json={}).json()["data"]["id"]
        endpoint = f"/api/teacher/tasks/{task}/proposals"
        quota = send_chat(client, teacher, "从题库选 10 道题组卷", task_id=task)
        draft = next(data for kind, data in quota if kind == "proposal")
        assert len(draft["payload"]["questions"]) < 10
        assert "实际找到" in "".join(data["text"] for kind, data in quota if kind == "text")
        paper_list = "/api/teacher/exams"
        assert client.get(paper_list, headers=teacher).json()["data"]["total"] == 0
        draft_id = draft["payload"]["questions"][0]["id"]
        edited = endpoint + "/" + draft["id"]
        assert client.patch(edited, headers=teacher, json={"version": 1, "question_ids": [draft_id, draft_id]}).status_code == 400
        assert client.patch(edited, headers=teacher, json={"version": 1, "question_ids": [2]}).status_code == 400
        record = client.post(edited + "/save", headers=teacher, json={"version": 1}).json()["data"]
        assert client.post(edited + "/save", headers=teacher, json={"version": 1}).json()["data"] == record
        saved_task = client.get(f"/api/teacher/tasks/{task}", headers=teacher).json()["data"]
        assert (saved_task["view"], saved_task["search"]) == ("exams", f"?paperId={record['paper_id']}")
        paper_url = paper_list + "/" + str(record["paper_id"])
        original = client.get(paper_url, headers=teacher).json()["data"]
        assert [q["id"] for q in original["questions"]] == [draft_id]
        assert "answer" not in original["questions"][0]
        assert "answer" in client.get(paper_url + "/review", headers=teacher).json()["data"]["questions"][0]
        next_turn = send_chat(client, teacher, "重新组卷", task_id=task, paper_id=record["paper_id"])
        later = next(data for kind, data in next_turn if kind == "proposal")
        assert client.delete(f"{paper_url}/questions/{draft_id}", headers=teacher).status_code == 200
        refreshed = client.get(f"/api/teacher/tasks/{task}", headers=teacher).json()["data"]["proposals"]
        assert next(row for row in refreshed if row["id"] == later["id"])["stale"]
        assert client.post(endpoint + f"/{later['id']}/save", headers=teacher, json={"version": 1}).status_code == 409
        assert client.get(paper_url, headers=teacher).json()["data"]["questions"] == []


def test_workspace_generates_required_questions_after_intent_only_model_reply(database, monkeypatch):
    from langchain_core.runnables import RunnableLambda

    from backend.app import chat
    from backend.app.questions import QuestionInput
    from backend.app.teacher_drafting import DraftIntent, DraftQuestions
    from backend.app.tutor_guard import Audit

    class IntentOnlyModel:
        def with_structured_output(self, schema, **_options):
            replies = {
                DraftIntent: DraftIntent(kind="questions"),
                DraftQuestions: DraftQuestions(questions=[
                    QuestionInput(stem="NaCl 中钠的化合价是多少？", type="single", options=["+1", "-1"],
                                  answer="A", difficulty=1),
                ]),
                Audit: Audit(allowed=True, reason="other", solving=False),
            }
            return RunnableLambda(lambda _messages: replies[schema])

    monkeypatch.setenv("CHEMAI_FAKE_MODEL", "0")
    monkeypatch.setattr(chat, "configured_model", IntentOnlyModel)
    with TestClient(create_app(database)) as client:
        teacher = auth(client, "teacher01")
        task = client.post("/api/teacher/tasks", headers=teacher, json={}).json()["data"]["id"]
        stream = send_chat(client, teacher, "出一道单选题", task_id=task)
        draft = next(data for kind, data in stream if kind == "proposal")
        assert [q["answer"] for q in draft["payload"]["questions"]] == ["A"]
