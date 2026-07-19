"""
顶层应用容器模块。

负责整合所有子容器（配置、数据库、MCP、LLM、Agent），
构建完整的依赖注入图谱。
"""

from dependency_injector import containers, providers

from core.container.agent_container import AgentContainer
from core.container.auth_container import AuthContainer
from core.container.config_container import ConfigContainer
from core.container.db_container import DbContainer
from core.container.llm_container import LLMContainer
from core.container.mcp_container import McpContainer
from core.container.rag_container import RagContainer


class AppContainer(containers.DeclarativeContainer):
    """
    应用根容器，聚合所有业务子容器。

    Attributes:
        config_container: 配置子容器，管理环境变量与配置加载。
        db_container: 数据库子容器，管理 Checkpointer 生命周期。
        mcp_container: MCP 子容器，管理 MCP 客户端与工具缓存。
        llm_container: LLM 子容器，管理大模型实例与工具绑定。
        agent_container: Agent 子容器，管理 LangGraph 编译图与服务。
    """

    config_container = providers.Container(
        ConfigContainer
    )

    db_container = providers.Container(
        DbContainer,
        settings=config_container.settings
    )

    auth_container = providers.Container(
        AuthContainer,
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

    agent_container = providers.Container(
        AgentContainer,
        mcp_tools=mcp_container.mcp_tools,
        checkpointer=db_container.checkpointer,
        llm_with_tools=llm_container.llm_with_tools,
        retriever=rag_container.retriever,
        prompt_engine=llm_container.prompt_engine,
    )
