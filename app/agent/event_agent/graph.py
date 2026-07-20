"""
Event Agent 的 LangGraph 图构建模块。

负责将 LLM 节点、确认节点、工具节点以及路由函数组装为完整的状态图，
并编译为可执行的 CompiledStateGraph。

图的执行流程：
START -> retrieval_node -> llm -> [tool_router] -> confirm / END
confirm -> [confirm_router] -> tool / llm / END
tool -> llm

支持多模型配置：
- LlmNode 接收 llms 字典，根据 state["model_name"] 动态选择模型
- 默认模型作为回退选项
"""

from langchain_core.messages import HumanMessage
from langgraph.constants import START,END
from langgraph.graph import StateGraph

from .nodes import LlmNode, ConfirmNode, RetrieverNode, ToolExecutorNode
from .router import create_tool_router, create_confirm_router
from .state import EventState


def create_event_graph(mcp_tools, checkpointer, prompt_engine, llms):
    """
    创建并编译 Event Agent 的状态图。

    Args:
        mcp_tools: MCP 工具对象列表，供 ToolExecutorNode 执行调用。
        checkpointer: 状态检查点存储器，用于持久化对话状态。
        llm_with_tools: 已绑定工具的默认 LLM 实例，用于生成回复和工具调用。
        retriever: RAG 检索器实例，用于从向量数据库检索相关文档。
        prompt_engine: 提示词模板引擎实例，用于加载和渲染提示词模板。
        llms: 多模型实例字典，键为模型标识，值为已绑定工具的模型实例（可选）。

    Returns:
        CompiledStateGraph: 编译后的可执行状态图。
    """
    builder = StateGraph(EventState)

    llm_node = LlmNode( prompt_engine, llms=llms)
    confirm_node = ConfirmNode( prompt_engine)
    retrieval_node = RetrieverNode( prompt_engine)
    executor_node = ToolExecutorNode(mcp_tools)

    builder.add_node(RetrieverNode.NAME, retrieval_node)
    builder.add_node(LlmNode.NAME, llm_node)
    builder.add_node(ConfirmNode.NAME, confirm_node)
    builder.add_node(ToolExecutorNode.NAME, executor_node)

    tool_router = create_tool_router(prompt_engine)
    confirm_router = create_confirm_router(prompt_engine)

    builder.add_edge(START, RetrieverNode.NAME)
    builder.add_edge(RetrieverNode.NAME, LlmNode.NAME)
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

    return builder.compile(
        checkpointer=checkpointer
    )
