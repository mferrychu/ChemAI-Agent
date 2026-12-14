from sqlalchemy import Boolean, Column, DateTime, Integer, Table, Text

from .storage import metadata

review_tasks = Table(
    "review_tasks", metadata,
    Column("student_id", Integer, primary_key=True),
    Column("question_id", Integer, primary_key=True),
    Column("level", Integer),
    Column("due_at", DateTime(timezone=True)),
    Column("event_at", DateTime(timezone=True)),
)

review_responses = Table(
    "review_responses", metadata,
    Column("student_id", Integer, primary_key=True),
    Column("question_id", Integer, primary_key=True),
    Column("answer", Text),
    Column("correct", Boolean),
    Column("answered_at", DateTime(timezone=True)),
    Column("wrong_answer", Text),
    Column("wrong_at", DateTime(timezone=True)),
)
