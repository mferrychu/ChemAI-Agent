import sqlalchemy as sa
from alembic import op

revision = "08_knowledge"
down_revision = "07_spaced_review"


def upgrade():
    op.create_table(
        "knowledge_points",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String, nullable=False),
        sa.Column("aliases", sa.JSON, nullable=False),
        sa.Column("parent_id", sa.Integer, sa.ForeignKey("knowledge_points.id")),
        sa.Column("created_by", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sqlite_autoincrement=True,
    )
    op.create_table(
        "question_knowledge_points",
        sa.Column("question_id", sa.Integer, sa.ForeignKey("questions.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("knowledge_point_id", sa.Integer, sa.ForeignKey("knowledge_points.id"), primary_key=True),
        sa.Column("weight", sa.Float, nullable=False),
        sa.CheckConstraint("weight > 0"),
    )
    op.create_index("ix_question_knowledge_point", "question_knowledge_points", ["knowledge_point_id"])
    op.execute("""
        INSERT INTO knowledge_points (name, aliases, created_by)
        SELECT question.knowledge_tag, '[]', question.created_by
        FROM questions AS question
        JOIN (
            SELECT MIN(id) AS id FROM questions WHERE knowledge_tag IS NOT NULL GROUP BY knowledge_tag
        ) AS first ON first.id = question.id
        ORDER BY question.id
    """)
    op.execute("""
        INSERT INTO question_knowledge_points (question_id, knowledge_point_id, weight)
        SELECT questions.id, knowledge_points.id, 1
        FROM questions JOIN knowledge_points ON knowledge_points.name = questions.knowledge_tag
    """)
    op.drop_column("questions", "knowledge_tag")


def downgrade():
    raise NotImplementedError("知识点迁移前请保留备份，恢复时使用升级前备份")
