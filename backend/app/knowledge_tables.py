from sqlalchemy import Column, Float, Integer, JSON, String, Table

from .storage import metadata

knowledge_points = Table(
    "knowledge_points", metadata,
    Column("id", Integer, primary_key=True),
    Column("name", String),
    Column("aliases", JSON),
    Column("parent_id", Integer),
    Column("created_by", Integer),
)
question_knowledge_points = Table(
    "question_knowledge_points", metadata,
    Column("question_id", Integer, primary_key=True),
    Column("knowledge_point_id", Integer, primary_key=True),
    Column("weight", Float),
)
