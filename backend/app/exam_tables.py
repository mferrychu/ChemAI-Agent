from sqlalchemy import Boolean, Column, DateTime, Float, Integer, String, Table, Text

from .storage import metadata

exam_papers = Table(
    "exam_papers", metadata,
    Column("id", Integer, primary_key=True),
    Column("name", String),
    Column("created_by", Integer),
    Column("status", String),
    Column("revision", Integer),
)
exam_question_references = Table(
    "exam_question_references", metadata,
    Column("paper_id", Integer, primary_key=True),
    Column("question_id", Integer, primary_key=True),
)
exam_paper_questions = Table(
    "exam_paper_questions", metadata,
    Column("paper_id", Integer, primary_key=True),
    Column("question_id", Integer, primary_key=True),
    Column("position", Integer),
)
exam_attempts = Table(
    "exam_attempts", metadata,
    Column("id", Integer, primary_key=True),
    Column("paper_id", Integer),
    Column("student_id", Integer),
    Column("class_id", Integer),
    Column("published_by", Integer),
    Column("published_at", DateTime(timezone=True)),
    Column("submitted_at", DateTime(timezone=True)),
    Column("graded_at", DateTime(timezone=True)),
    Column("status", String),
    Column("score", Float),
)
exam_question_responses = Table(
    "exam_question_responses", metadata,
    Column("attempt_id", Integer, primary_key=True),
    Column("question_id", Integer, primary_key=True),
    Column("answer", Text),
    Column("correct", Boolean),
)
