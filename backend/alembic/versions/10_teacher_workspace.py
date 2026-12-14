import sqlalchemy as sa
from alembic import op

revision = "10_teacher_workspace"
down_revision = "09_adaptive_practice"


def upgrade():
    op.add_column("exam_papers", sa.Column("revision", sa.Integer, nullable=False, server_default="0"))
    op.create_table(
        "teacher_tasks",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("teacher_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("title", sa.String, nullable=False),
        sa.Column("view", sa.String, nullable=False),
        sa.Column("search", sa.String, nullable=False, server_default=""),
        sa.Column("paper_id", sa.Integer, sa.ForeignKey("exam_papers.id", ondelete="SET NULL")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_teacher_tasks_owner", "teacher_tasks", ["teacher_id", "updated_at"])
    op.create_table(
        "teacher_proposals",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("task_id", sa.String, sa.ForeignKey("teacher_tasks.id"), nullable=False),
        sa.Column("payload", sa.JSON, nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("saved", sa.JSON),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_teacher_proposals_task", "teacher_proposals", ["task_id", "created_at"])


def downgrade():
    op.drop_table("teacher_proposals")
    op.drop_table("teacher_tasks")
    op.drop_column("exam_papers", "revision")
