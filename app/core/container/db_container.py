# core/container/db_container.py

import os
from contextlib import contextmanager

from dependency_injector import containers, providers

@contextmanager
def create_checkpointer(settings):

    cp_type = settings.CHECKPOINTER_TYPE.lower()
    saver = None
    if cp_type == "memory":
        from langgraph.checkpoint.memory import InMemorySaver
        saver = InMemorySaver()

    elif cp_type == "sqlite":
        import aiosqlite
        from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
        db_path = settings.SQLITE_PATH
        os.makedirs(
            os.path.dirname(db_path) or ".",
            exist_ok=True
        )
        async def init():

            conn = await aiosqlite.connect(
                db_path
            )
            saver = AsyncSqliteSaver(conn)
            saver._conn = conn
            return saver
        saver =  init()

    elif cp_type == "postgres":
        import psycopg
        from langgraph.checkpoint.postgres import PostgresSaver
        dsn = (
            f"postgresql://"
            f"{settings.POSTGRES_USER}:"
            f"{settings.POSTGRES_PASSWORD}@"
            f"{settings.POSTGRES_HOST}:"
            f"{settings.POSTGRES_PORT}/"
            f"{settings.POSTGRES_DATABASE}"
        )
        conn = psycopg.connect(
            dsn,
            autocommit=True
        )
        saver = PostgresSaver(conn)
        saver.setup()
        saver._conn = conn


    else:
        raise ValueError(
            f"Unknown checkpointer type: {cp_type}"
        )
    try:
        yield saver
    finally:
        close_checkpointer(saver)


async def close_checkpointer(checkpointer):

    if hasattr(checkpointer, "_conn"):
        conn = checkpointer._conn
        if hasattr(conn, "close"):
            result = conn.close()
            if hasattr(result, "__await__"):
                await result


class DbContainer(containers.DeclarativeContainer):

    settings = providers.Dependency()

    checkpointer = providers.Resource(
        create_checkpointer,
        settings=settings,
    )