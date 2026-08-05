"""
Chat 业务子容器模块。

负责组装 ChatService——把 LangGraph 图（来自 agent_container，基础设施层）
和 ThreadService（来自 thread_container，会话元数据层）注入到 ChatService 中。

依赖方向：
    ChatService（业务层）
        → graph（agent_container，基础设施层）
        → ThreadService（thread_container，会话元数据层）

之前 chat_service 直接在 agent_container 里实例化，
导致基础设施层反向依赖业务层，已修正。
"""

from dependency_injector import containers, providers

from app.modules.chat.chat_service import ChatService
from app.modules.chat.task_manager import TaskManager


class ChatContainer(containers.DeclarativeContainer):
    """
    Chat 业务子容器。

    Attributes:
        graph: 外部注入的 LangGraph 编译图（来自 agent_container）。
        thread_service: 外部注入的 ThreadService（来自 thread_container）。
        chat_service: ChatService 工厂，每次请求创建新实例。
    """

    graph = providers.Dependency()
    thread_service = providers.Dependency()
    task_manager = providers.Singleton(TaskManager)
    chat_service = providers.Factory(
        ChatService,
        graph=graph,
        thread_service=thread_service,
        task_manager = task_manager,
    )
