"""Alembic environment. Uses the application's settings so there is one source for the DB URL."""

from sqlalchemy import engine_from_config, pool

import app.models  # noqa: F401 - registers tables on Base.metadata
from alembic import context
from app.config import get_settings
from app.db import Base

config = context.config
target_metadata = Base.metadata
url = get_settings().database_url


def run_offline() -> None:
    context.configure(
        url=url, target_metadata=target_metadata, literal_binds=True, render_as_batch=url.startswith("sqlite")
    )
    with context.begin_transaction():
        context.run_migrations()


def run_online() -> None:
    connectable = engine_from_config({"sqlalchemy.url": url}, prefix="sqlalchemy.", poolclass=pool.NullPool)
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=url.startswith("sqlite"),
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_offline()
else:
    run_online()
