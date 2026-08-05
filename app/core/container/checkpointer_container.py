"""
数据库/Checkpointer 容器模块。

根据配置动态创建不同类型的 LangGraph Checkpointer（memory、sqlite、postgres），
并管理其生命周期（连接、关闭）。
"""



from dependency_injector import containers, providers

from app.db.checkpointer import create_checkpointer


class CheckPointerContainer(containers.DeclarativeContainer):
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