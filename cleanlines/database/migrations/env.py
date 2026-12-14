"""Run by every "alembic" command. It connects to the database and hands over the models."""
import os

from alembic import context
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

from cleanlines.config import INSTANCE_FOLDER, Config
from cleanlines.database.models import Base

os.makedirs(INSTANCE_FOLDER, exist_ok=True)  # where the SQLite file lives

# A plain engine rather than our Database class, which makes SQLite enforce foreign keys. SQLite
# changes a column by rebuilding the whole table, and that fails while other tables point at it.
engine = create_engine(Config.DATABASE_URL, poolclass=NullPool)
with engine.connect() as connection:
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        render_as_batch=True,  # "batch" is that rebuild-the-table way of changing SQLite tables
    )
    with context.begin_transaction():
        context.run_migrations()
