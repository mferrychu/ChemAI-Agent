from sqlalchemy import Boolean, Column, DateTime, Integer, Table, Text

from .storage import metadata

practice_prompts = Table(
    "practice_prompts", metadata,
    Column("id", Integer, primary_key=True),
    Column("student_id", Integer),
    Column("question_id", Integer),
    Column("progress_version", Integer),
    Column("target_level", Integer),
    Column("difficulty", Integer),
)
practice_responses = Table(
    "practice_responses", metadata,
    Column("id", Integer, primary_key=True),
    Column("prompt_id", Integer),
    Column("student_id", Integer),
    Column("question_id", Integer),
    Column("answer", Text),
    Column("correct", Boolean),
    Column("answered_at", DateTime(timezone=True)),
    Column("target_level", Integer),
    Column("difficulty", Integer),
    Column("next_level", Integer),
    Column("correct_streak", Integer),
)
