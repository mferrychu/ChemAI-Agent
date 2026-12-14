from alembic import context
from sqlalchemy import create_engine


def migrate(connection):
    context.configure(connection=connection, render_as_batch=True, transactional_ddl=True)
    with context.begin_transaction():
        context.run_migrations()


connection = context.config.attributes.get("connection")
if connection is None:
    with create_engine(context.config.get_main_option("sqlalchemy.url")).begin() as connection:
        migrate(connection)
else:
    migrate(connection)
