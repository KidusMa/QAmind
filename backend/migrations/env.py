from alembic import context

from app import models
from app.db import get_engine

target = models.Base.metadata


def include(obj, name, type_, reflected, compare_to):
    return not (type_ == "table" and reflected and name.startswith("checkpoint"))  # owned by LangGraph


with get_engine().connect() as connection:
    context.configure(connection=connection, target_metadata=target, include_object=include)
    with context.begin_transaction():
        context.run_migrations()
