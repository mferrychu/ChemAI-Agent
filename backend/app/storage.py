from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from pwdlib import PasswordHash
from alembic import command
from alembic.config import Config
from sqlalchemy import URL, DateTime, Integer, JSON, MetaData, String, Table, Text, Column
from sqlalchemy import create_engine, event, insert, select
from sqlalchemy.pool import NullPool

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATABASE = ROOT / "chemai.db"
DEMO_USERNAMES = frozenset({"admin01", "teacher01", "student01", "student02"})
metadata = MetaData()
questions = Table(
    "questions", metadata,
    Column("id", Integer, primary_key=True),
    Column("stem", Text),
    Column("type", String),
    Column("options", JSON),
    Column("answer", Text),
    Column("explanation", Text),
    Column("difficulty", Integer),
    Column("status", String),
    Column("created_by", Integer),
    Column("created_at", DateTime(timezone=True)),
)


def utcnow():
    return datetime.now(timezone.utc)


def database_engine(path):
    engine = create_engine(URL.create("sqlite", database=str(Path(path).resolve())), poolclass=NullPool)

    @event.listens_for(engine, "connect")
    def foreign_keys(connection, _record):
        connection.execute("PRAGMA foreign_keys = ON")

    return engine


@contextmanager
def locked_write(engine, *, busy_timeout_ms=None):
    with engine.begin() as connection:
        if busy_timeout_ms is not None:
            connection.exec_driver_sql(f"PRAGMA busy_timeout = {int(busy_timeout_ms)}")
        # 在读业务状态前获得写锁，避免并发写入依据同一份旧状态。
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        yield connection


def migrate(connection, revision="head"):
    config = Config()
    config.set_main_option("script_location", str(ROOT / "backend" / "alembic"))
    config.attributes["connection"] = connection
    command.upgrade(config, revision)


def seed_questions(connection, created_by=None):
    if connection.scalar(select(questions.c.id).limit(1)) is not None:
        return []
    examples = [
        ("下列物质中属于电解质的是", "single", ["NaCl", "蔗糖", "CO2"], "A", 2, "approved"),
        ("配平：Fe + O2 → Fe3O4", "fill", [], "3Fe + 2O2 → Fe3O4", 2, "draft"),
        ("关于氧化还原反应，下列说法正确的是", "multiple",
         ["氧化剂得电子", "还原剂失电子", "化合价不变"], "AB", 3, "pending"),
    ]
    statement = insert(questions).returning(questions.c.id, sort_by_parameter_order=True)
    return connection.scalars(statement, [
        dict(stem=stem, type=kind, options=options, answer=answer, difficulty=difficulty,
             status=status, created_by=created_by, created_at=utcnow())
        for stem, kind, options, answer, difficulty, status in examples
    ]).all()


def initialize(engine):
    # SQLite's legacy transaction mode otherwise autocommits the first DDL.
    with locked_write(engine) as connection:
        migrate(connection)


def initialize_demo(engine, *, require_empty=False):
    with locked_write(engine) as connection:
        migrate(connection)
        if require_empty and connection.scalar(select(users.c.id).limit(1)) is not None:
            raise ValueError("演示数据只能导入空库。")
        teacher_id = seed_accounts(connection)
        question_ids = seed_questions(connection, teacher_id)
        if question_ids:
            seed_knowledge(connection, teacher_id, question_ids)


def seed_knowledge(connection, teacher_id, question_ids):
    from .knowledge_tables import knowledge_points, question_knowledge_points

    for name, ids in (("氧化还原", question_ids[:2]), ("氧化还原反应", question_ids[2:])):
        point_id = connection.scalar(
            insert(knowledge_points).values(name=name, aliases=[], created_by=teacher_id)
            .returning(knowledge_points.c.id),
        )
        connection.execute(insert(question_knowledge_points), [
            {"question_id": question_id, "knowledge_point_id": point_id, "weight": 1} for question_id in ids
        ])


users = Table(
    "users", metadata,
    Column("id", Integer, primary_key=True),
    Column("username", String),
    Column("name", String),
    Column("role", String),
    Column("password_hash", String),
    Column("class_id", Integer),
)
classes = Table(
    "classes", metadata,
    Column("id", Integer, primary_key=True),
    Column("name", String),
    Column("teacher_id", Integer),
    Column("seed_key", String),
)


def seed_accounts(connection):
    teacher_id = connection.scalar(select(users.c.id).where(users.c.username == "teacher01"))
    if teacher_id is None:
        teacher_id = connection.scalar(insert(users).values(
            username="teacher01", name="化学老师", role="teacher",
            password_hash=PasswordHash.recommended().hash("chemai123"),
        ).returning(users.c.id))
    class_id = connection.scalar(select(classes.c.id).where(classes.c.seed_key == "default"))
    if class_id is None:
        class_id = connection.scalar(insert(classes).values(
            name="高一（1）班", teacher_id=teacher_id, seed_key="default",
        ).returning(classes.c.id))
    for username, name, role, membership in (
        ("admin", "管理员", "admin", None),
        ("student01", "学生一", "student", class_id),
        ("student02", "学生二", "student", class_id),
    ):
        if connection.scalar(select(users.c.id).where(users.c.username == username)) is None:
            connection.execute(insert(users).values(
                username=username, name=name, role=role, class_id=membership,
                password_hash=PasswordHash.recommended().hash("chemai123"),
            ))
    return teacher_id
