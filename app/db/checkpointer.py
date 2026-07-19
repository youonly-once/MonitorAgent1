"""
LangGraph Checkpointer 工厂模块。

根据配置动态创建不同类型的 Checkpointer（memory / sqlite / postgres），
并管理其生命周期（连接、关闭）。

使用 async context manager 是因为 SQLite 分支需要异步初始化连接
（aiosqlite.connect 是 async 的）。
"""

import os
from contextlib import asynccontextmanager


@asynccontextmanager
async def create_checkpointer(settings):
    """
    根据配置创建对应类型的 Checkpointer。

    支持三种类型：
    - memory: InMemorySaver（内存，重启丢失，仅用于快速调试）。
    - sqlite: AsyncSqliteSaver（异步 SQLite，本地持久化，开发环境推荐）。
    - postgres: PostgresSaver（PostgreSQL，生产环境使用）。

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
        # aiosqlite.connect 是协程，必须 await
        conn = await aiosqlite.connect(db_path)
        saver = AsyncSqliteSaver(conn)
        saver._conn = conn
        # 创建 checkpointer 表结构（若不存在）
        # AsyncSqliteSaver 的 setup 是 async 方法
        await saver.setup()

    elif cp_type == "postgres":
        from psycopg_pool import ConnectionPool
        from langgraph.checkpoint.postgres import PostgresSaver
        dsn = (
            f"postgresql://"
            f"{settings.POSTGRES_USER}:"
            f"{settings.POSTGRES_PASSWORD}@"
            f"{settings.POSTGRES_HOST}:"
            f"{settings.POSTGRES_PORT}/"
            f"{settings.POSTGRES_DATABASE}"
        )
        # 使用连接池而非单连接，支持并发读写
        # min_size: 常驻最小连接数，max_size: 最大连接数
        pool = ConnectionPool(
            conninfo=dsn,
            min_size=2,
            max_size=10,
            kwargs={"autocommit": True},
        )
        saver = PostgresSaver(pool)
        saver.setup()
        saver._pool = pool

    else:
        raise ValueError(
            f"Unknown checkpointer type: {cp_type}"
        )

    try:
        yield saver
    finally:
        await close_checkpointer(saver)


async def close_checkpointer(checkpointer):
    """
    安全关闭 Checkpointer 及其底层数据库连接/连接池。

    Args:
        checkpointer: 任意类型的 Checkpointer 实例。
    """

    # 优先关闭连接池（psycopg_pool ConnectionPool 是同步的 close）
    if hasattr(checkpointer, "_pool"):
        pool = checkpointer._pool
        if hasattr(pool, "close"):
            pool.close()
        return

    # 单连接模式（SQLite 等）
    if hasattr(checkpointer, "_conn"):
        conn = checkpointer._conn
        if hasattr(conn, "close"):
            result = conn.close()
            if hasattr(result, "__await__"):
                await result
