"""
Agent 基础设施子容器模块。

只负责 LangGraph 图的组装——把 LLM、工具、Checkpointer、RAG、PromptEngine
等基础设施依赖注入到 create_event_graph 中，产出可执行的 CompiledStateGraph。

业务层（ChatService）的注入由 chat_container 负责，避免基础设施层反向依赖业务层。

支持多模型配置：
- 接收 llms 多模型字典，传递给 create_event_graph
- LlmNode 根据 state["model_name"] 动态选择模型
- ContextCompactNode 使用同一份 llms 对历史消息进行摘要压缩
- 注入 settings，使压缩路由可以读取每模型 max_context / ratio
支持可选的重排序服务：
- rerank_service 传递给 RetrieverNode，启用检索后的二次打分排序
支持工具分组路由：
- group_manager 传递给 create_event_graph，启用分组选择和动态工具绑定
- group_manager 不为 None 时，工具列表从 group_manager.all_tools 获取
- group_manager 为 None 时，使用 all_tools 作为兜底
"""

from dependency_injector import containers, providers

from app.agent.event_agent.graph import create_event_graph


class AgentContainer(containers.DeclarativeContainer):
    """
    Agent 基础设施子容器。

    Attributes:
        checkpointer: 状态检查点存储器。
        retriever: RAG 检索器实例。
        prompt_engine: 提示词模板引擎实例。
        llms: 多模型实例字典，键为模型标识，值为模型实例。
        settings: 全局配置实例，供压缩路由解析阈值。
        rerank_service: 重排序服务实例（可选）。
        group_manager: 工具分组管理器实例（可能为 None）。
            不为 None 时工具列表从 group_manager.all_tools 获取。
        all_tools: 全量工具列表（兜底，group_manager 为 None 时使用）。
        graph: 编译后的 LangGraph 状态图单例（唯一对外暴露项）。
    """

    checkpointer = providers.Dependency()
    retriever = providers.Dependency()
    prompt_engine = providers.Dependency()
    llms = providers.Dependency()
    settings = providers.Dependency()
    rerank_service = providers.Dependency()
    group_manager = providers.Dependency()
    all_tools = providers.Dependency(default=None)

    graph = providers.Singleton(
        create_event_graph,
        checkpointer=checkpointer,
        prompt_engine=prompt_engine,
        llms=llms,
        retriever=retriever,
        all_tools=all_tools,
        settings=settings,
        rerank_service=rerank_service,
        group_manager=group_manager,
    )
