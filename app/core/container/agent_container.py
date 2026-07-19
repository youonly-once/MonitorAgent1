"""
Agent 基础设施子容器模块。

只负责 LangGraph 图的组装——把 LLM、工具、Checkpointer、RAG、PromptEngine
等基础设施依赖注入到 create_event_graph 中，产出可执行的 CompiledStateGraph。

业务层（ChatService）的注入由 chat_container 负责，避免基础设施层反向依赖业务层。
"""

from dependency_injector import containers, providers

from agent.event_agent.graph import create_event_graph


class AgentContainer(containers.DeclarativeContainer):
    """
    Agent 基础设施子容器。

    Attributes:
        mcp_tools: 外部注入的 MCP 工具列表。
        checkpointer: 外部注入的状态检查点存储器。
        llm_with_tools: 外部注入的已绑定工具的大模型实例。
        retriever: 外部注入的 RAG 检索器实例。
        prompt_engine: 外部注入的提示词模板引擎实例。
        graph: 编译后的 LangGraph 状态图单例（唯一对外暴露项）。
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
