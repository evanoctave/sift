from alembic import context
from sqlmodel import SQLModel

import sift.db.models  # noqa: F401  (registers the tables)
from sift.db.session import get_engine

with get_engine().connect() as connection:
    context.configure(connection=connection, target_metadata=SQLModel.metadata, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()
