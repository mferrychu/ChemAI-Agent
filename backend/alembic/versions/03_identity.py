import sqlalchemy as sa
from alembic import op
from pwdlib import PasswordHash

revision = "03_identity"
down_revision = "02_questions"


def upgrade():
    users = op.create_table(
        "users",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("username", sa.String, nullable=False, unique=True),
        sa.Column("name", sa.String, nullable=False),
        sa.Column("role", sa.String, nullable=False),
        sa.Column("password_hash", sa.String, nullable=False),
        sa.Column("class_id", sa.Integer, sa.ForeignKey("classes.id")),
        sa.CheckConstraint("role IN ('teacher', 'student', 'admin')", name="ck_users_role"),
    )
    op.create_table(
        "classes",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String, nullable=False),
        sa.Column("teacher_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("seed_key", sa.String, unique=True),
    )
    connection = op.get_bind()
    if connection.scalar(sa.text("SELECT 1 FROM questions LIMIT 1")) is not None:
        teacher_id = connection.scalar(users.insert().values(
            username="teacher01", name="化学老师", role="teacher",
            password_hash=PasswordHash.recommended().hash("chemai123"),
        ).returning(users.c.id))
        backfill_creators(connection, teacher_id)
    with op.batch_alter_table("questions") as batch:
        batch.alter_column("created_by", existing_type=sa.Integer(), nullable=False)
        batch.create_foreign_key("fk_questions_creator", "users", ["created_by"], ["id"])


def backfill_creators(connection, teacher_id):
    connection.execute(sa.text(
        "UPDATE questions SET created_by = :teacher_id "
        "WHERE created_by IS NULL OR NOT EXISTS (SELECT 1 FROM users WHERE users.id = questions.created_by)"
    ), {"teacher_id": teacher_id})


def downgrade():
    with op.batch_alter_table("questions") as batch:
        batch.drop_constraint("fk_questions_creator", type_="foreignkey")
        batch.alter_column("created_by", existing_type=sa.Integer(), nullable=True)
    op.execute("UPDATE users SET class_id = NULL")
    op.drop_table("classes")
    op.drop_table("users")
