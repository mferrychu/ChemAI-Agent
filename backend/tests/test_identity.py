from datetime import datetime, timedelta, timezone
from importlib import import_module

from fastapi.testclient import TestClient
from pwdlib import PasswordHash
from sqlalchemy import insert, select, update

from backend.app.main import create_app as create_unseeded_app
from backend.tests.conftest import create_demo_app as create_app
from backend.app.storage import classes, database_engine, migrate, questions, seed_questions, users
from backend.tests.conftest import auth, bearer, sign_in

QUESTION = {"stem": "测试新题", "type": "single", "options": ["甲", "乙"], "answer": "A", "difficulty": 1}


def test_upgrade_chapter_two_without_rewriting_existing_questions(database):
    engine = database_engine(database)
    with engine.begin() as connection:
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        migrate(connection, "02_questions")
        seed_questions(connection)
        connection.execute(update(questions).where(questions.c.id == 1).values(stem="修改过的种子题"))
        connection.execute(update(questions).where(questions.c.id == 2).values(created_by=1))
        connection.execute(insert(questions).values(
            **QUESTION, status="draft", created_by=999, created_at=datetime.now(timezone.utc),
        ))
        before = connection.execute(select(questions).order_by(questions.c.id)).mappings().all()

    for _ in range(2):
        with TestClient(create_app(database)) as client:
            teacher = sign_in(client)
            admin = auth(client, "admin")
            records = client.get("/api/questions", headers=admin).json()["data"]
            assert len(records) == 4
            for row, old in zip(records, before, strict=True):
                assert {k: v for k, v in row.items() if k not in {"created_at", "created_by"}} == {
                    k: v for k, v in old.items() if k not in {"created_at", "created_by"}
                }
                assert datetime.fromisoformat(row["created_at"]).replace(tzinfo=None) == old["created_at"]
                assert row["created_by"] == teacher["user"]["id"]
            assert len(client.get("/api/classes", headers=admin).json()["data"]) == 1

    with engine.connect() as connection:
        accounts = connection.execute(select(users)).mappings().all()
        assert {row["username"] for row in accounts} == {"teacher01", "admin", "student01", "student02"}
        assert len({row["class_id"] for row in accounts if row["role"] == "student"}) == 1
        assert all(row["password_hash"].startswith("$argon2") for row in accounts)
        assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []
        assert connection.exec_driver_sql("PRAGMA table_info(questions)").all()[8][3] == 1
    engine.dispose()


def test_backfill_keeps_a_valid_creator_other_than_the_default_teacher(database):
    backfill = import_module("backend.alembic.versions.03_identity").backfill_creators
    engine = database_engine(database)
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql("BEGIN IMMEDIATE")
            migrate(connection, "02_questions")
            seed_questions(connection)
            # Arrange the state after identity creation and before the ownership constraint.
            connection.exec_driver_sql("CREATE TABLE users (id INTEGER PRIMARY KEY)")
            connection.exec_driver_sql("INSERT INTO users (id) VALUES (1), (42)")
            connection.execute(update(questions).where(questions.c.id == 1).values(created_by=42))
            connection.execute(update(questions).where(questions.c.id == 2).values(created_by=999))
            backfill(connection, teacher_id=1)
            assert connection.scalars(select(questions.c.created_by).order_by(questions.c.id)).all() == [42, 1, 1]
    finally:
        engine.dispose()


def test_roles_filter_by_teacher_and_protect_creation(database):
    engine = database_engine(database)
    with TestClient(create_app(database)) as client:
        with engine.begin() as connection:
            teacher_id = connection.scalar(insert(users).values(
                username="teacher02", name="第二位教师", role="teacher",
                password_hash=PasswordHash.recommended().hash("chemai123"),
            ).returning(users.c.id))
            other_class = connection.scalar(insert(classes).values(
                name="高一（2）班", teacher_id=teacher_id,
            ).returning(classes.c.id))
            connection.execute(update(users).where(users.c.username == "student02").values(class_id=other_class))

        first, second, admin, student = (auth(client, name) for name in
                                          ("teacher01", "teacher02", "admin", "student01"))
        assert client.get("/api/questions").status_code == 401
        for headers, expected in (({}, 401), (student, 403), (first, 422)):
            malformed = client.post("/api/questions", content="{", headers=headers | {
                "Content-Type": "application/json",
            })
            assert malformed.status_code == expected
        for route in ("/api/questions", "/api/classes"):
            assert client.get(route, headers=student).status_code == 403
        for identity in (admin, student):
            assert client.post("/api/questions", json=QUESTION, headers=identity).status_code == 403
        assert client.get("/api/questions", headers=second).json()["data"] == []
        first_questions = client.get("/api/questions", headers=first).json()["data"]
        assert len(first_questions) == 3
        assert all(row["created_by"] == first_questions[0]["created_by"] for row in first_questions)
        assert first_questions[0]["created_by"] != teacher_id
        created = client.post("/api/questions", json=QUESTION | {"created_by": first_questions[0]["created_by"]},
                              headers=second)
        assert created.status_code == 201
        assert created.json()["data"]["created_by"] == teacher_id
        assert client.get("/api/questions", headers=first).json()["data"] == first_questions
        assert client.get("/api/questions", headers=admin).json()["data"] == first_questions + [created.json()["data"]]

        first_classes = client.get("/api/classes", headers=first).json()["data"]
        second_classes = client.get("/api/classes", headers=second).json()["data"]
        assert len(first_classes) == 1 and first_classes[0]["id"] != other_class
        assert [record["id"] for record in second_classes] == [other_class]
        assert client.get("/api/classes", headers=admin).json()["data"] == first_classes + second_classes

    with TestClient(create_app(database)) as client:
        assert client.get("/api/questions", headers=auth(client, "teacher02")).json()["data"] == [created.json()["data"]]
    with engine.connect() as connection:
        assert connection.scalar(select(users.c.class_id).where(users.c.username == "student02")) == other_class
    engine.dispose()


def test_only_expired_access_can_trigger_refresh_and_retry_creates_once(database):
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    start = now
    with TestClient(create_app(database, clock=lambda: now)) as client:
        tokens = sign_in(client)
        fresh = bearer(tokens["access_token"])
        refresh = {"refresh_token": tokens["refresh_token"]}
        invalid = [None, bearer(tokens["refresh_token"]), bearer("invalid")]
        now = start + timedelta(minutes=29, seconds=59)
        assert client.get("/api/questions", headers=fresh).status_code == 200
        before = client.get("/api/questions", headers=fresh).json()["data"]
        now = start + timedelta(minutes=30)
        for headers in invalid:
            rejected = client.get("/api/questions", headers=headers)
            assert rejected.status_code == 401
            assert rejected.json()["error"]["code"] == "UNAUTHORIZED"
        rejected = client.post("/api/questions", headers=fresh, json=QUESTION)
        assert rejected.status_code == 401
        assert rejected.json()["error"]["code"] == "ACCESS_TOKEN_EXPIRED"
        renewed = client.post("/api/auth/refresh", json=refresh).json()["data"]
        assert set(renewed) == {"access_token"}
        headers = bearer(renewed["access_token"])
        assert client.get("/api/questions", headers=headers).json()["data"] == before
        created = client.post("/api/questions", headers=headers, json=QUESTION)
        assert created.status_code == 201
        assert client.get("/api/questions", headers=headers).json()["data"] == before + [created.json()["data"]]

        now = start + timedelta(days=7, seconds=-1)
        last = client.post("/api/auth/refresh", json=refresh)
        assert last.status_code == 200
        final_access = bearer(last.json()["data"]["access_token"])
        assert client.get("/api/questions", headers=final_access).status_code == 200
        now = start + timedelta(days=7)
        assert client.get("/api/questions", headers=final_access).status_code == 401
        assert client.post("/api/auth/refresh", json=refresh).status_code == 401


def test_unknown_user_and_wrong_password_return_same_error(database):
    with TestClient(create_app(database)) as client:
        first, second = [client.post("/api/auth/login", json={"username": username, "password": "wrong"})
                         for username in ("unknown", "teacher01")]
        assert first.status_code == second.status_code == 401
        assert first.json() == second.json()
        assert auth(client, "teacher01")


def test_regular_startup_only_migrates(database):
    engine = database_engine(database)
    try:
        with TestClient(create_unseeded_app(database)) as client:
            assert client.get("/api/health").status_code == 200
        with engine.begin() as connection:
            for table in (users, classes, questions):
                assert connection.execute(select(table)).first() is None
            connection.execute(insert(users).values(
                username="admin", name="管理员", role="admin",
                password_hash=PasswordHash.recommended().hash("111"),
            ))

        with TestClient(create_unseeded_app(database)) as client:
            assert client.post("/api/auth/login", json={"username": "admin", "password": "111"}).status_code == 200
            assert client.post(
                "/api/auth/login", json={"username": "admin01", "password": "chemai123"},
            ).status_code == 401
        with engine.connect() as connection:
            assert connection.scalars(select(users.c.username)).all() == ["admin"]
    finally:
        engine.dispose()
