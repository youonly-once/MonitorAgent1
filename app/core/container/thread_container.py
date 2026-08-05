"""
会话管理子容器模块。

管理 ThreadService 实例，复用 auth_container 的 session_factory
（Thread 表与 User 表同在 auth DB 中，共享 engine）。
"""

from dependency_injector import containers, providers

from app.modules.thread.thread_service import ThreadService


class ThreadContainer(containers.DeclarativeContainer):
    """
    会话管理子容器。

    Attributes:
        session_factory: 外部注入的异步 Session 工厂（来自 auth_container）。
        thread_service: ThreadService 单例。
    """

    session_factory = providers.Dependency()

    thread_service = providers.Singleton(
        ThreadService,
        session_factory=session_factory,
    )
