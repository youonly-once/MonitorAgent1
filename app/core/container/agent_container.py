"""
Agent 容器模块。

负责整合 LLM、工具、Checkpointer 等依赖，编译并生成 LangGraph 图实例，
同时提供 AgentService 的工厂方法。
"""

from dependency_injector import containers, providers

from agent.event_agent.graph import create_event_graph
from app.services.agent_service import AgentService


class AgentContainer(containers.DeclarativeContainer):
    """
    Agent 子容器。

    Attributes:
        mcp_tools: 外部注入的 MCP 工具列表。
        checkpointer: 外部注入的状态检查点存储器。
        llm_with_tools: 外部注入的已绑定工具的大模型实例。
        retriever: 外部注入的 RAG 检索器实例。
        graph: 编译后的 LangGraph 状态图单例。
        agent_service: AgentService 工厂，每次请求创建新实例。
    """
    mcp_tools = providers.Dependency()
    checkpointer = providers.Dependency()
    llm_with_tools = providers.Dependency()
    retriever = providers.Dependency()
    prompt_engine = providers.Dependency()

    graph = providers.Singleton(
        create_event_graph,
        mcp_tools=mcp_tools,
        checkpointer=checkpointer,
        llm_with_tools=llm_with_tools,
        retriever=retriever,
        prompt_engine=prompt_engine,
    )

    agent_service = providers.Factory(
        AgentService,
        graph=graph
    )
