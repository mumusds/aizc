"""Alembic environment. Run through app.migrate.upgrade, which supplies the connection and its transaction."""

from alembic import context
from sqlalchemy import Connection

connection: Connection = context.config.attributes["connection"]
context.configure(connection=connection, version_table_schema=context.config.attributes["version_schema"])
with context.begin_transaction():
    context.run_migrations()
