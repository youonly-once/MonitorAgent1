"""
用户库数据库引擎工厂模块。

根据配置动态创建 SQLAlchemy 异步引擎，支持 SQLite / PostgreSQL / MySQL
三种数据库类型，通过 AUTH_DB_TYPE 配置项切换，业务层无感知。

与 checkpointer 数据库完全隔离，各自拥有独立的 engine / Base / session。
"""

import os

from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine


def create_auth_engine(settings) -> AsyncEngine:
    """
    根据配置创建用户库的异步 SQLAlchemy 引擎。

    支持的数据库类型：
    - sqlite: 使用 aiosqlite 驱动，文件型数据库
    - postgres: 使用 asyncpg 驱动，需安装 asyncpg 包
    - mysql: 使用 aiomysql 驱动，需安装 aiomysql 包

    Args:
        settings: 应用配置对象，需提供 AUTH_DB_TYPE 及对应连接参数。

    Returns:
        AsyncEngine: 配置好的 SQLAlchemy 异步引擎实例。

    Raises:
        ValueError: 当 AUTH_DB_TYPE 配置不支持时抛出。
    """
    db_type = settings.AUTH_DB_TYPE.lower()
    echo = settings.LOG_LEVEL == "DEBUG"

    if db_type == "sqlite":
        db_path = settings.AUTH_DB_PATH
        os.makedirs(os.path.dirname(db_path) or ".", exist_ok=True)
        url = f"sqlite+aiosqlite:///{db_path}"
        return create_async_engine(url, echo=echo)

    elif db_type == "postgres":
        url = (
            f"postgresql+asyncpg://"
            f"{settings.AUTH_DB_USER}:{settings.AUTH_DB_PASSWORD}@"
            f"{settings.AUTH_DB_HOST}:{settings.AUTH_DB_PORT}/"
            f"{settings.AUTH_DB_NAME}"
        )
        return create_async_engine(
            url,
            echo=echo,
            pool_size=10,
            max_overflow=20,
            pool_pre_ping=True,
            pool_recycle=3600,
            pool_use_lifo=True,
        )

    elif db_type == "mysql":
        url = (
            f"mysql+aiomysql://"
            f"{settings.AUTH_DB_USER}:{settings.AUTH_DB_PASSWORD}@"
            f"{settings.AUTH_DB_HOST}:{settings.AUTH_DB_PORT}/"
            f"{settings.AUTH_DB_NAME}"
        )
        return create_async_engine(
            url,
            echo=echo,
            pool_size=10,
            max_overflow=20,
            pool_pre_ping=True,
            pool_recycle=3600,
            pool_use_lifo=True,
        )

    raise ValueError(f"Unsupported AUTH_DB_TYPE: {db_type}")
