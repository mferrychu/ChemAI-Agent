import pytest
from fastapi.testclient import TestClient

from backend.tests.conftest import create_demo_app as create_app

from backend.tests.conftest import auth


def test_health(database):
    with TestClient(create_app(database)) as client:
        assert client.get("/api/health").json() == {
            "success": True, "data": {"status": "ok"}, "error": None,
        }
        assert set(client.get("/api/missing").json()) == {"success", "data", "error"}


def test_seed_and_persist_questions_across_restarts(database, monkeypatch):
    payload = {"stem": "测试多选", "type": "multiple", "options": ["甲", "乙", "丙"],
               "answer": "C,A", "difficulty": 2}
    with TestClient(create_app(database)) as client:
        seeds = client.get("/api/questions", headers=auth(client)).json()["data"]
        assert len(seeds) == 3
        assert {row["status"] for row in seeds} == {"approved", "draft", "pending"}
        created = client.post("/api/questions", headers=auth(client), json=payload)
        assert created.status_code == 201
        record = created.json()["data"]
        assert record["answer"] == "AC"
        assert record["status"] == "draft"
        assert record["explanation"] is None
    with monkeypatch.context() as cwd:
        cwd.chdir(database.parent)
        for _ in range(2):
            with TestClient(create_app(database)) as client:
                assert client.get("/api/questions", headers=auth(client)).json()["data"] == seeds + [record]


@pytest.mark.parametrize("changes", [
    {"answer": "C"}, {"difficulty": 4}, {"options": ["甲"]}, {"type": "essay"},
    {"type": "fill", "options": ["甲", "乙"]},
])
def test_invalid_question_is_rejected(database, changes):
    question = {"stem": "测试", "type": "single", "options": ["甲", "乙"],
                "answer": "A", "difficulty": 1} | changes
    with TestClient(create_app(database)) as client:
        response = client.post("/api/questions", headers=auth(client), json=question)
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "VALIDATION_ERROR"
        assert len(client.get("/api/questions", headers=auth(client)).json()["data"]) == 3


def test_fill_answer_preserves_original_text(database):
    with TestClient(create_app(database)) as client:
        response = client.post("/api/questions", headers=auth(client), json={
            "stem": "填空", "type": "fill", "answer": "  NaCl  ", "difficulty": 1,
        })
        assert response.status_code == 201
        assert response.json()["data"]["answer"] == "  NaCl  "
        assert response.json()["data"]["options"] == []
