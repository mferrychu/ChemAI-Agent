import sqlalchemy as sa
from alembic import op

revision = "11_teacher_task_management"
down_revision = "10_teacher_workspace"


def upgrade():
    op.add_column("teacher_tasks", sa.Column("deleted_at", sa.DateTime(timezone=True)))
    op.add_column("teacher_tasks", sa.Column("title_edited", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade():
    op.drop_column("teacher_tasks", "title_edited")
    op.drop_column("teacher_tasks", "deleted_at")
