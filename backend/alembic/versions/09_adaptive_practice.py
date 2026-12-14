import sqlalchemy as sa
from alembic import op

revision = "09_adaptive_practice"
down_revision = "08_knowledge"


def upgrade():
    op.create_table(
        "practice_prompts",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("student_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("question_id", sa.Integer, sa.ForeignKey("questions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("progress_version", sa.Integer, nullable=False),
        sa.Column("target_level", sa.Integer, nullable=False),
        sa.Column("difficulty", sa.Integer, nullable=False),
        sqlite_autoincrement=True,
    )
    op.create_table(
        "practice_responses",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("prompt_id", sa.Integer, sa.ForeignKey("practice_prompts.id"), unique=True, nullable=False),
        sa.Column("student_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("question_id", sa.Integer, sa.ForeignKey("questions.id"), nullable=False),
        sa.Column("answer", sa.Text, nullable=False),
        sa.Column("correct", sa.Boolean, nullable=False),
        sa.Column("answered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("target_level", sa.Integer, nullable=False),
        sa.Column("difficulty", sa.Integer, nullable=False),
        sa.Column("next_level", sa.Integer, nullable=False),
        sa.Column("correct_streak", sa.Integer, nullable=False),
    )
    op.create_index("ix_practice_responses_student", "practice_responses", ["student_id", "id"])
    op.create_index("ix_practice_responses_question", "practice_responses", ["question_id"])


def downgrade():
    op.drop_table("practice_responses")
    op.drop_table("practice_prompts")
