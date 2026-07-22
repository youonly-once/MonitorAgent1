"""
顶层应用容器模块。

负责整合所有子容器，构建完整的依赖注入图谱。

依赖层次（从下到上）：
    基础设施层：config / db(checkpointer) / mcp / llm / rag
    基础设施层：agent_container（组装 LangGraph 图）
    业务层：    auth_container / thread_container（共享 auth engine）
    业务层：    chat_container（依赖 agent_container.graph + thread_container）
"""

from dependency_injector import containers, providers

from core.container.agent_container import AgentContainer
from core.container.auth_container import AuthContainer
from core.container.chat_container import ChatContainer
from core.container.checkpointer_container import CheckPointerContainer
from core.container.config_container import ConfigContainer
from core.container.llm_container import LLMContainer
from core.container.mcp_container import McpContainer
from core.container.rag_container import RagContainer
from core.container.thread_container import ThreadContainer


class AppContainer(containers.DeclarativeContainer):
    """
    应用根容器，聚合所有业务子容器。

    Attributes:
        config_container: 配置子容器，管理环境变量与配置加载。
        db_container: 数据库子容器，管理 Checkpointer 生命周期。
        mcp_container: MCP 子容器，管理 MCP 客户端与工具缓存。
        llm_container: LLM 子容器，管理大模型实例与工具绑定。
        rag_container: RAG 子容器，管理检索器实例。
        agent_container: Agent 基础设施子容器，组装 LangGraph 图。
        auth_container: 认证子容器，管理用户库 engine / session / AuthService。
        thread_container: 会话子容器，管理 ThreadService（复用 auth engine）。
        chat_container: Chat 业务子容器，组装 ChatService（依赖 graph + thread_service）。
    """

    # ── 基础设施层 ────────────────────────────────────────────
    config_container = providers.Container(
        ConfigContainer
    )

    db_container = providers.Container(
        CheckPointerContainer,
        settings=config_container.settings
    )

    mcp_container = providers.Container(
        McpContainer,
        settings=config_container.settings
    )

    llm_container = providers.Container(
        LLMContainer,
        settings=config_container.settings,
        mcp_tools=mcp_container.mcp_tools,
    )

    rag_container = providers.Container(
        RagContainer,
        settings=config_container.settings,
    )

    # Agent 基础设施层：只组装 LangGraph 图，不涉及业务逻辑
    agent_container = providers.Container(
        AgentContainer,
        mcp_tools=mcp_container.mcp_tools,
        checkpointer=db_container.checkpointer,
        retriever=rag_container.retriever,
        prompt_engine=llm_container.prompt_engine,
        llms=llm_container.llms,
        settings=config_container.settings,
    )

    # ── 业务层 ────────────────────────────────────────────────
    # auth_container 先于 thread_container 创建，
    # 因为 thread_container 复用 auth_container 的 session_factory
    auth_container = providers.Container(
        AuthContainer,
        settings=config_container.settings
    )

    # 会话管理：与 auth 共享同一 auth engine（Thread 表与 User 表同库）
    thread_container = providers.Container(
        ThreadContainer,
        session_factory=auth_container.session_factory,
    )

    # Chat 业务层：依赖 agent_container.graph（基础设施）+ thread_container（业务）
    # 修正了原先 agent_container 反向依赖 modules/chat 的层级颠倒问题
    chat_container = providers.Container(
        ChatContainer,
        graph=agent_container.graph,
        thread_service=thread_container.thread_service,
    )
