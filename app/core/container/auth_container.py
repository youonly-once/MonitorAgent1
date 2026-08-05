"""
认证子容器模块。

管理 AuthService、数据库引擎、Session 工厂等认证相关依赖。
与 db_container（checkpointer）完全独立，各自拥有自己的 engine 和 Base。
"""

from dependency_injector import containers, providers
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.db.database_engine import create_auth_engine
from app.modules.auth.auth_service import AuthService


def _create_auth_service(session_factory, settings) -> AuthService:
    """
    从 settings 中提取认证相关配置，构造 AuthService。

    为什么要这个适配函数：
    dependency_injector 的 providers.Dependency() 在容器定义阶段还未被注入实际值，
    不能直接访问 settings.SECRET_KEY 等属性（会返回 Provider 对象，触发 AttributeError）。
    必须在运行时由函数接收整个 settings 对象后再访问其字段。

    Args:
        session_factory: 异步 Session 工厂。
        settings: 应用配置对象。

    Returns:
        AuthService: 配置好的认证服务实例。
    """
    return AuthService(
        session_factory=session_factory,
        secret_key=settings.SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
        access_token_expire_minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES,
        refresh_token_expire_days=settings.REFRESH_TOKEN_EXPIRE_DAYS,
    )


class AuthContainer(containers.DeclarativeContainer):
    """
    认证子容器。

    Attributes:
        settings: 外部注入的配置依赖。
        engine: 用户库异步引擎（单例）。
        session_factory: 异步 Session 工厂。
        auth_service: 认证服务实例。
    """

    settings = providers.Dependency()

    engine = providers.Singleton(
        create_auth_engine,
        settings=settings,
    )

    session_factory = providers.Singleton(
        lambda engine: async_sessionmaker(
            bind=engine,
            expire_on_commit=False,
            autoflush=False,
        ),
        engine=engine,
    )

    auth_service = providers.Singleton(
        _create_auth_service,
        session_factory=session_factory,
        settings=settings,
    )
