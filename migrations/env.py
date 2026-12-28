"""Alembic environment: URL from settings env (ADR-0008).

Precedence: WARPSPEED_DATABASE_URL → sqlite:///$WARPSPEED_DB_PATH →
sqlite:///backend/state.db. No ORM models exist (the store is raw SQL), so
target_metadata is None and migrations are hand-written DDL.
"""

from __future__ import annotations

import os
from logging.config import fileConfig

from sqlalchemy import engine_from_config, pool

from alembic import context

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

url = os.environ.get("WARPSPEED_DATABASE_URL") or (
    "sqlite:///" + os.environ.get("WARPSPEED_DB_PATH", "backend/state.db")
)
config.set_main_option("sqlalchemy.url", url)
target_metadata = None


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=url.startswith("sqlite"),
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    cfg = config.get_section(config.config_ini_section, {})
    connectable = engine_from_config(cfg, prefix="sqlalchemy.", poolclass=pool.NullPool)
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=url.startswith("sqlite"),
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
