import sqlalchemy as sa
from alembic import op

revision = "05_exam_workflow"
down_revision = "03_identity"


def upgrade():
    op.create_table(
        "exam_papers",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String, nullable=False),
        sa.Column("created_by", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("status", sa.String, nullable=False),
        sa.CheckConstraint("status IN ('draft', 'published')"),
    )
    for name in ("exam_question_references", "exam_paper_questions"):
        order = [sa.Column("position", sa.Integer, nullable=False), sa.UniqueConstraint("paper_id", "position")] if name == "exam_paper_questions" else []
        op.create_table(
            name,
            sa.Column("paper_id", sa.Integer, sa.ForeignKey("exam_papers.id"), primary_key=True),
            sa.Column("question_id", sa.Integer, sa.ForeignKey("questions.id"), primary_key=True),
            *order,
        )
    op.create_table(
        "exam_attempts",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("paper_id", sa.Integer, sa.ForeignKey("exam_papers.id"), nullable=False),
        sa.Column("student_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("class_id", sa.Integer, sa.ForeignKey("classes.id"), nullable=False),
        sa.Column("published_by", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True)),
        sa.Column("graded_at", sa.DateTime(timezone=True)),
        sa.Column("status", sa.String, nullable=False),
        sa.Column("score", sa.Float),
        sa.UniqueConstraint("paper_id", "student_id"),
        sa.CheckConstraint("status IN ('pending', 'in_progress', 'submitted', 'graded')"),
    )
    op.create_index("ix_exam_attempts_student", "exam_attempts", ["student_id"])
    op.create_index("ix_exam_attempts_publication", "exam_attempts", ["paper_id", "class_id"])
    op.create_table(
        "exam_question_responses",
        sa.Column("attempt_id", sa.Integer, sa.ForeignKey("exam_attempts.id"), primary_key=True),
        sa.Column("question_id", sa.Integer, sa.ForeignKey("questions.id"), primary_key=True),
        sa.Column("answer", sa.Text, nullable=False),
        sa.Column("correct", sa.Boolean),
    )


def downgrade():
    for name in ("exam_question_responses", "exam_attempts", "exam_paper_questions",
                 "exam_question_references", "exam_papers"):
        op.drop_table(name)
