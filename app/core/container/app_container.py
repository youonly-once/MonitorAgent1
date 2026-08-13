"""
顶层应用容器模块。

负责整合所有子容器，构建完整的依赖注入图谱。

依赖层次（从下到上）：
    基础设施层：config / db(checkpointer) / mcp / llm / rag
    基础设施层：agent_container（组装 LangGraph 图）
    业务层：    auth_container / thread_container（共享 auth engine）
    业务层：    chat_container（依赖 agent_container.graph + thread_container）

RAG 工具注入流程：
    rag_container.retriever → create_rag_tool() → rag_tools
    rag_tools + mcp_tools → llm_container (绑定到 LLM)
    rag_tools + mcp_tools → agent_container (工具执行)

工具分组路由：
    当 TOOL_GROUP_ENABLED=True 时：
    - ToolGroupManager 管理工具分组映射
    - LLM 容器创建基础模型（不绑工具），运行时动态 bind
    - Agent 容器注入 group_manager，启用 GroupSelectNode
"""

from dependency_injector import containers, providers

from app.agent.tools.common import get_common_tools
from app.agent.tools.rag_search import create_rag_tool
from app.utils.tool_group_manager import ToolGroupManager
from app.core.container.agent_container import AgentContainer
from app.core.container.auth_container import AuthContainer
from app.core.container.chat_container import ChatContainer
from app.core.container.checkpointer_container import CheckPointerContainer
from app.core.container.config_container import ConfigContainer
from app.core.container.llm_container import LLMContainer
from app.core.container.mcp_container import McpContainer
from app.core.container.rag_container import RagContainer
from app.core.container.thread_container import ThreadContainer


def _assemble_all_tools(mcp_tools, rag_tools, common_tools=None):
    """
    合并 MCP 工具、RAG 工具与通用工具为统一工具列表。

    Args:
        mcp_tools: MCP 工具列表（可为空/None）。
        rag_tools: RAG 工具列表（可为空/None）。
        common_tools: 通用工具列表（可为空/None）。

    Returns:
        list: 合并后的工具列表。
    """
    all_tools = list(mcp_tools or [])
    if rag_tools:
        all_tools.extend(rag_tools)
    if common_tools:
        all_tools.extend(common_tools)
    return all_tools


def _create_rag_tools(milvus_stores, vector_store, rerank_service=None) -> list:
    """
    为每个 Milvus collection 创建独立的 RAG 工具。

    当 MILVUS_COLLECTION_NAME 配置多个集合时，每个集合生成一个独立的工具，
    工具名称格式为 retrieve_knowledge_from_{collection_name}，
    描述中包含集合名称以便 LLM 区分。

    Args:
        milvus_stores: Milvus 向量存储字典（集合名 → 实例）。
        vector_store: 当前选中的向量存储（用于 chroma 或单集合模式）。
        rerank_service: 重排序服务实例（可选），用于对检索结果进行二次排序。

    Returns:
        list: RAG 工具列表。
    """
    tools = []
    if milvus_stores:
        for name, store in milvus_stores.items():
            safe_name = name.replace("-", "_").replace(".", "_")
            tool = create_rag_tool(
                store,
                tool_name=f"retrieve_knowledge_from_{safe_name}",
                description=f"从知识库 '{name}' 中检索相关信息来回答用户问题。当用户询问与 {name} 相关的话题时，使用此工具获取知识背景。",
                rerank_service=rerank_service,
            )
            tools.append(tool)
    elif vector_store:
        tools.append(create_rag_tool(vector_store, rerank_service=rerank_service))
    return tools


def _create_group_manager(all_tools, mcp_servers, rag_tools, common_tools=None):
    """
    创建工具分组管理器。

    根据 MCP 服务器配置的 group 字段和工具列表构建分组映射。

    Args:
        all_tools: 全量工具列表。
        mcp_servers: MCP 服务器配置字典。
        rag_tools: RAG 工具列表。
        common_tools: 通用工具列表（可选）。

    Returns:
        ToolGroupManager | None: 分组管理器实例，TOOL_GROUP_ENABLED=False 时返回 None。
    """
    if not mcp_servers:
        return None
    return ToolGroupManager(
        all_tools=all_tools,
        mcp_servers=mcp_servers,
        rag_tools=rag_tools,
        common_tools=common_tools,
    )


class AppContainer(containers.DeclarativeContainer):
    """
    应用根容器，聚合所有业务子容器。

    Attributes:
        config_container: 配置子容器，管理环境变量与配置加载。
        db_container: 数据库子容器，管理 Checkpointer 生命周期。
        mcp_container: MCP 子容器，管理 MCP 客户端与工具缓存。
        rag_container: RAG 子容器，管理检索器实例。
        rag_tools: 从检索器创建的 RAG 工具列表。
        all_tools: 合并 MCP + RAG 的完整工具列表。
        group_manager: 工具分组管理器实例（分组路由模式下启用）。
        llm_container: LLM 子容器，管理大模型实例与工具绑定。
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

    rag_container = providers.Container(
        RagContainer,
        settings=config_container.settings,
    )

    # 创建 RAG 工具：为每个 Milvus collection 创建独立工具
    rag_tools = providers.Factory(
        _create_rag_tools,
        milvus_stores=rag_container.milvus_stores,
        vector_store=rag_container.vector_store,
        rerank_service=rag_container.rerank_service,
    )

    # 通用本地工具（时间查询等）
    common_tools = providers.Singleton(get_common_tools)

    # 合并所有工具（MCP + RAG + 通用）
    all_tools = providers.Callable(
        _assemble_all_tools,
        mcp_tools=mcp_container.mcp_tools,
        rag_tools=rag_tools,
        common_tools=common_tools,
    )

    # 工具分组管理器（根据 MCP 服务器配置和工具列表构建分组映射）
    group_manager = providers.Singleton(
        _create_group_manager,
        all_tools=all_tools,
        mcp_servers=config_container.settings.provided.mcp_servers,
        rag_tools=rag_tools,
        common_tools=common_tools,
    )

    llm_container = providers.Container(
        LLMContainer,
        settings=config_container.settings,
        mcp_tools=mcp_container.mcp_tools,
        extra_tools=rag_tools,
    )

    # Agent 基础设施层：只组装 LangGraph 图，不涉及业务逻辑
    # group_manager 不为 None 时从 group_manager.all_tools 取工具，
    # 为 None 时使用 all_tools 兜底。
    agent_container = providers.Container(
        AgentContainer,
        all_tools=all_tools,
        checkpointer=db_container.checkpointer,
        retriever=rag_container.retriever,
        prompt_engine=llm_container.prompt_engine,
        llms=llm_container.llms,
        settings=config_container.settings,
        rerank_service=rag_container.rerank_service,
        group_manager=group_manager,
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
