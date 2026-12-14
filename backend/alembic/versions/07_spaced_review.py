import sqlalchemy as sa
from alembic import op

revision = "07_spaced_review"
down_revision = "05_exam_workflow"


def upgrade():
    op.add_column("questions", sa.Column("knowledge_tag", sa.String))
    questions = sa.table(
        "questions", sa.column("stem"), sa.column("type"), sa.column("answer"),
        sa.column("created_by"), sa.column("knowledge_tag"),
    )
    teacher = sa.select(sa.column("id")).select_from(
        sa.table("users", sa.column("id"), sa.column("username")),
    ).where(sa.column("username") == "teacher01").scalar_subquery()
    for stem, kind, answer, tag in (
        ("下列物质中属于电解质的是", "single", "A", "氧化还原"),
        ("配平：Fe + O2 → Fe3O4", "fill", "3Fe + 2O2 → Fe3O4", "氧化还原"),
        ("关于氧化还原反应，下列说法正确的是", "multiple", "AB", "氧化还原反应"),
    ):
        op.get_bind().execute(questions.update().where(
            questions.c.created_by == teacher, questions.c.stem == stem,
            questions.c.type == kind, questions.c.answer == answer,
        ).values(knowledge_tag=tag))

    op.create_table(
        "review_tasks",
        sa.Column("student_id", sa.Integer, sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("question_id", sa.Integer, sa.ForeignKey("questions.id"), primary_key=True),
        sa.Column("level", sa.Integer, nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True)),
        sa.Column("event_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("(level BETWEEN 0 AND 4 AND due_at IS NOT NULL) OR (level = 5 AND due_at IS NULL)"),
    )
    op.create_index("ix_review_tasks_due", "review_tasks", ["student_id", "due_at"])
    op.create_table(
        "review_responses",
        sa.Column("student_id", sa.Integer, sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("question_id", sa.Integer, sa.ForeignKey("questions.id"), primary_key=True),
        sa.Column("answer", sa.Text, nullable=False),
        sa.Column("correct", sa.Boolean, nullable=False),
        sa.Column("answered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("wrong_answer", sa.Text),
        sa.Column("wrong_at", sa.DateTime(timezone=True)),
    )


def downgrade():
    op.drop_table("review_responses")
    op.drop_index("ix_review_tasks_due", table_name="review_tasks")
    op.drop_table("review_tasks")
    op.drop_column("questions", "knowledge_tag")
