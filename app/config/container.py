import asyncio
import os
import traceback

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver

from app.config.settings import settings


class Container:
    def __init__(self):
        self.settings = settings
        self.checkpointer_instances = {}

    def startup(self):
        self._init_checkpointer()

    async def async_startup(self):
        await self._async_init_checkpointer()

    def shutdown(self):
        pass

    async def async_shutdown(self):
        for cp in self.checkpointer_instances.values():
            if hasattr(cp, "conn") and hasattr(cp.conn, "close"):
                await cp.conn.close()
        self.checkpointer_instances = {}

    def _init_checkpointer(self):
        cp_type = self.settings.CHECKPOINTER_TYPE.lower()

        if cp_type == "memory":
            self.checkpointer_instances[cp_type] = InMemorySaver()

        elif cp_type == "sqlite":
            import aiosqlite
            from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

            db_path = self.settings.SQLITE_PATH
            os.makedirs(os.path.dirname(db_path) or ".", exist_ok=True)

            async def _create_async_sqlite():
                conn = await aiosqlite.connect(db_path)
                return AsyncSqliteSaver(conn)

            try:
                self.checkpointer_instances[cp_type] = asyncio.run(_create_async_sqlite())
            except RuntimeError:
                # 在已有事件循环中（如 FastAPI startup），需要异步初始化
                pass

        elif cp_type == "postgres":
            try:
                from langgraph_postgres import PostgresSaver
                import psycopg
            except ImportError as e:
                raise ImportError(
                    "Missing dependencies for postgres. "
                    "Run: pip install langgraph-checkpoint-postgres psycopg-binary"
                ) from e

            dsn = (
                f"postgresql://{self.settings.POSTGRES_USER}:{self.settings.POSTGRES_PASSWORD}"
                f"@{self.settings.POSTGRES_HOST}:{self.settings.POSTGRES_PORT}/{self.settings.POSTGRES_DATABASE}"
            )
            conn = psycopg.connect(dsn, autocommit=True)
            saver = PostgresSaver(conn)
            saver.setup()
            self.checkpointer_instances[cp_type] = saver

    async def _async_init_checkpointer(self):
        cp_type = self.settings.CHECKPOINTER_TYPE.lower()

        if cp_type == "memory":
            self.checkpointer_instances[cp_type] = InMemorySaver()

        elif cp_type == "sqlite":
            import aiosqlite
            from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

            db_path = self.settings.SQLITE_PATH
            os.makedirs(os.path.dirname(db_path) or ".", exist_ok=True)

            conn = await aiosqlite.connect(db_path)
            self.checkpointer_instances[cp_type] = AsyncSqliteSaver(conn)

        elif cp_type == "postgres":
            try:
                from langgraph_postgres import PostgresSaver
                import psycopg
            except ImportError as e:
                raise ImportError(
                    "Missing dependencies for postgres. "
                    "Run: pip install langgraph-checkpoint-postgres psycopg-binary"
                ) from e

            dsn = (
                f"postgresql://{self.settings.POSTGRES_USER}:{self.settings.POSTGRES_PASSWORD}"
                f"@{self.settings.POSTGRES_HOST}:{self.settings.POSTGRES_PORT}/{self.settings.POSTGRES_DATABASE}"
            )
            conn = psycopg.connect(dsn, autocommit=True)
            saver = PostgresSaver(conn)
            saver.setup()
            self.checkpointer_instances[cp_type] = saver

    def get_checkpointer(self) -> BaseCheckpointSaver:
        cp_type = self.settings.CHECKPOINTER_TYPE.lower()
        if cp_type not in self.checkpointer_instances:
            self._init_checkpointer()
        return self.checkpointer_instances[cp_type]


container = Container()