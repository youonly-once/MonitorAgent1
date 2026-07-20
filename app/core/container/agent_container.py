"""
Agent 基础设施子容器模块。

只负责 LangGraph 图的组装——把 LLM、工具、Checkpointer、RAG、PromptEngine
等基础设施依赖注入到 create_event_graph 中，产出可执行的 CompiledStateGraph。

业务层（ChatService）的注入由 chat_container 负责，避免基础设施层反向依赖业务层。

支持多模型配置：
- 接收 llms 多模型字典，传递给 create_event_graph
- LlmNode 根据 state["model_name"] 动态选择模型
"""

from dependency_injector import containers, providers

from agent.event_agent.graph import create_event_graph


class AgentContainer(containers.DeclarativeContainer):
    """
    Agent 基础设施子容器。

    Attributes:
        mcp_tools: 外部注入的 MCP 工具列表。
        checkpointer: 外部注入的状态检查点存储器。
        llm_with_tools: 外部注入的已绑定工具的大模型实例（默认模型）。
        retriever: 外部注入的 RAG 检索器实例。
        prompt_engine: 外部注入的提示词模板引擎实例。
        llms: 外部注入的多模型实例字典。
        graph: 编译后的 LangGraph 状态图单例（唯一对外暴露项）。
    """

    mcp_tools = providers.Dependency()
    checkpointer = providers.Dependency()
    #retriever = providers.Dependency()
    prompt_engine = providers.Dependency()
    llms = providers.Dependency()

    graph = providers.Singleton(
        create_event_graph,
        mcp_tools=mcp_tools,
        checkpointer=checkpointer,
        #retriever=retriever,
        prompt_engine=prompt_engine,
        llms=llms,
    )
