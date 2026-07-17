"""
Event Agent 的 LangGraph 图构建模块。

负责将 LLM 节点、确认节点、工具节点以及路由函数组装为完整的状态图，
并编译为可执行的 CompiledStateGraph。

图的执行流程：
START -> llm -> [tool_router] -> confirm / END
confirm -> [confirm_router] -> tool / llm / END
tool -> llm
"""

from langchain_core.messages import HumanMessage
from langgraph.constants import START
from langgraph.graph import StateGraph

from .nodes import LlmNode, ConfirmNode, RetrieverNode, ToolExecutorNode
from .router import *
from .state import EventState


def create_event_graph(mcp_tools, checkpointer, llm_with_tools, retriever):
    """
    创建并编译 Event Agent 的状态图。

    Args:
        mcp_tools: MCP 工具对象列表，供 ToolExecutorNode 执行调用。
        checkpointer: 状态检查点存储器，用于持久化对话状态。
        llm_with_tools: 已绑定工具的 LLM 实例，用于生成回复和工具调用。
        retriever: RAG 检索器实例，用于从向量数据库检索相关文档。

    Returns:
        CompiledStateGraph: 编译后的可执行状态图。
    """
    builder = StateGraph(EventState)

    # 直接实例化节点
    llm_node = LlmNode(llm_with_tools)
    confirm_node = ConfirmNode(llm_with_tools)
    retrieval_node = RetrieverNode(retriever)

    builder.add_node("retrieval_node", retrieval_node)
    builder.add_node("llm", llm_node)
    builder.add_node("confirm", confirm_node)
    builder.add_node("tool", ToolExecutorNode(mcp_tools))

    builder.add_edge(START, "retrieval_node")
    builder.add_edge("retrieval_node", "llm")
    builder.add_conditional_edges(
        "llm",
        tool_router,
        {
            "confirm": "confirm",
            "llm": "llm",
            END: END
        }
    )

    builder.add_conditional_edges(
        "confirm",
        confirm_router,
        {
            "tool": "tool",
            "llm": "llm",
            END: END
        }
    )

    builder.add_edge("tool", "llm")

    return builder.compile(
        checkpointer=checkpointer
    )
