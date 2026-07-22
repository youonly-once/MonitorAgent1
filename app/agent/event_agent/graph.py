"""
Event Agent 的 LangGraph 图构建模块。

负责将 LLM 节点、确认节点、工具节点、上下文压缩节点以及路由函数组装为
完整的状态图，并编译为可执行的 CompiledStateGraph。

图的执行流程：
START -> retrieval_node -> [context_compact_router] -> compact_node / llm
compact_node -> llm
llm -> [tool_router] -> confirm / END
confirm -> [confirm_router] -> tool / llm / END
tool -> llm

支持多模型配置：
- LlmNode 接收 llms 字典，根据 state["model_name"] 动态选择模型
- ContextCompactNode 使用同一份 llms 对历史消息进行摘要压缩
- 默认模型作为回退选项
"""

from langgraph.constants import START, END
from langgraph.graph import StateGraph

from utils.image_util import display_graph
from .nodes import (
    LlmNode,
    ConfirmNode,
    RetrieverNode,
    ToolExecutorNode,
    ContextCompactNode,
)
from .router import (
    create_tool_router,
    create_confirm_router,
    create_context_compact_router,
)
from .state import EventState


def create_event_graph(
    mcp_tools,
    checkpointer,
    prompt_engine,
    llms,
    retriever,
    settings=None,
):
    """
    创建并编译 Event Agent 的状态图。

    Args:
        mcp_tools: MCP 工具对象列表，供 ToolExecutorNode 执行调用。
        checkpointer: 状态检查点存储器，用于持久化对话状态。
        prompt_engine: 提示词模板引擎实例，用于加载和渲染提示词模板。
        llms: 多模型实例字典，键为模型标识，值为已绑定工具的模型实例（可选）。
        retriever: RAG 检索器实例，用于从向量数据库检索相关文档。
        settings: 全局配置对象，用于上下文压缩阈值解析（可选）。

    Returns:
        CompiledStateGraph: 编译后的可执行状态图。
    """
    builder = StateGraph(EventState)

    llm_node = LlmNode(prompt_engine, llms=llms)
    confirm_node = ConfirmNode(prompt_engine)
    retrieval_node = RetrieverNode(retriever=retriever, prompt_engine=prompt_engine)
    executor_node = ToolExecutorNode(mcp_tools)
    compact_node = ContextCompactNode(
        llms=llms, prompt_engine=prompt_engine, settings=settings
    )

    builder.add_node(RetrieverNode.NAME, retrieval_node)
    builder.add_node(LlmNode.NAME, llm_node)
    builder.add_node(ConfirmNode.NAME, confirm_node)
    builder.add_node(ToolExecutorNode.NAME, executor_node)
    builder.add_node(ContextCompactNode.NAME, compact_node)

    tool_router = create_tool_router(prompt_engine)
    confirm_router = create_confirm_router(prompt_engine)
    compact_router = create_context_compact_router(
        prompt_engine=prompt_engine, settings=settings
    )

    builder.add_edge(START, RetrieverNode.NAME)
    # retrieval_node 之后根据是否超阈值，决定直接走 LLM 还是先压缩
    builder.add_conditional_edges(
        RetrieverNode.NAME,
        compact_router,
        {
            ContextCompactNode.NAME: ContextCompactNode.NAME,
            LlmNode.NAME: LlmNode.NAME,
        }
    )
    # 压缩完成后回到 LLM
    builder.add_edge(ContextCompactNode.NAME, LlmNode.NAME)

    builder.add_conditional_edges(
        LlmNode.NAME,
        tool_router,
        {
            ConfirmNode.NAME: ConfirmNode.NAME,
            LlmNode.NAME: LlmNode.NAME,
            END: END
        }
    )

    builder.add_conditional_edges(
        ConfirmNode.NAME,
        confirm_router,
        {
            ToolExecutorNode.NAME: ToolExecutorNode.NAME,
            LlmNode.NAME: LlmNode.NAME,
            END: END
        }
    )

    builder.add_edge(ToolExecutorNode.NAME, LlmNode.NAME)

    builder_compile = builder.compile(checkpointer=checkpointer)
    display_graph(builder_compile)
    return builder_compile
