"""
数据库/Checkpointer 容器模块。

根据配置动态创建不同类型的 LangGraph Checkpointer（memory、sqlite、postgres），
并管理其生命周期（连接、关闭）。
"""

# core/container/db_container.py

import os
from contextlib import contextmanager

from dependency_injector import containers, providers

@contextmanager
def create_checkpointer(settings):
    """
    根据配置创建对应类型的 Checkpointer。

    支持三种类型：
    - memory: InMemorySaver（内存，重启丢失）。
    - sqlite: AsyncSqliteSaver（异步 SQLite，需手动管理连接）。
    - postgres: PostgresSaver（PostgreSQL，需 psycopg 驱动）。

    Args:
        settings: 应用配置对象，包含 CHECKPOINTER_TYPE 及对应连接参数。

    Yields:
        Any: 创建好的 Checkpointer 实例。

    Raises:
        ValueError: 当 CHECKPOINTER_TYPE 配置不支持时抛出。
    """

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
    """
    安全关闭 Checkpointer 及其底层数据库连接。

    Args:
        checkpointer: 任意类型的 Checkpointer 实例。
    """

    if hasattr(checkpointer, "_conn"):
        conn = checkpointer._conn
        if hasattr(conn, "close"):
            result = conn.close()
            if hasattr(result, "__await__"):
                await result


class DbContainer(containers.DeclarativeContainer):
    """
    数据库子容器。

    Attributes:
        settings: 外部注入的配置依赖。
        checkpointer: 根据配置动态创建的 Checkpointer 资源。
    """

    settings = providers.Dependency()

    checkpointer = providers.Resource(
        create_checkpointer,
        settings=settings,
    )