"""
Event Agent 的 LangGraph 图构建模块。

将 RAG 检索节点、LLM 子图、确认节点、工具节点以及路由函数组装为
完整的状态图，并编译为可执行的 CompiledStateGraph。

图的执行流程：
START -> retrieval_node -> llm_subgraph -> [tool_router] -> confirm / END
confirm -> [confirm_router] -> tool / llm_subgraph / END
tool -> llm_subgraph

LLM 子图内部封装了上下文压缩循环：
prompt -> context_check -> [compress_router] -> compact_node(循环) / llm -> END
提示词在子图入口渲染一次，context_check 与 llm 均从 state 读取，避免重复渲染。
主图通过共享字段（messages、model_name、context、usage）与子图自动同步状态。

支持多模型配置：
- llms 字典传入子图，由 LlmNode 根据 state["model_name"] 动态选择模型
- ContextCompactNode 使用同一份 llms 对历史消息进行摘要压缩
- 默认模型作为回退选项
"""

from langgraph.constants import START, END
from langgraph.graph import StateGraph

from utils.image_util import display_graph
from .llm_graph.graph import create_llm_subgraph
from .nodes import (
    ApproveToolNode,
    RetrieverNode,
    ToolExecutorNode,
)
from .router import (
    LLM_SUBGRAPH_NAME,
    create_tool_approval_router,
    create_tool_decision_router,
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

    # 主图节点
    retrieval_node = RetrieverNode(retriever=retriever, prompt_engine=prompt_engine)
    confirm_node = ApproveToolNode(prompt_engine)
    executor_node = ToolExecutorNode(mcp_tools)

    # LLM 子图：封装 context_check -> compact(循环) -> prompt -> llm
    llm_subgraph = create_llm_subgraph(
        prompt_engine=prompt_engine,
        llms=llms,
        settings=settings,
    )

    builder.add_node(RetrieverNode.NAME, retrieval_node)
    builder.add_node(LLM_SUBGRAPH_NAME, llm_subgraph)
    builder.add_node(ApproveToolNode.NAME, confirm_node)
    builder.add_node(ToolExecutorNode.NAME, executor_node)

    tool_approve_router = create_tool_approval_router(prompt_engine)
    tool_decision_router = create_tool_decision_router(prompt_engine)

    # 入口：RAG 检索
    builder.add_edge(START, RetrieverNode.NAME)

    # 检索完成后进入 LLM 子图（子图内部自动处理压缩）
    builder.add_edge(RetrieverNode.NAME, LLM_SUBGRAPH_NAME)

    # LLM 子图输出后，根据是否有 tool_calls 决定走向
    builder.add_conditional_edges(
        LLM_SUBGRAPH_NAME,
        tool_approve_router,
        {
            ApproveToolNode.NAME: ApproveToolNode.NAME,
            LLM_SUBGRAPH_NAME: LLM_SUBGRAPH_NAME,
            END: END
        }
    )

    # 确认节点后根据审批结果决定走向
    builder.add_conditional_edges(
        ApproveToolNode.NAME,
        tool_decision_router,
        {
            ToolExecutorNode.NAME: ToolExecutorNode.NAME,
            LLM_SUBGRAPH_NAME: LLM_SUBGRAPH_NAME,
            END: END
        }
    )

    # 工具执行完成后回到 LLM 子图
    builder.add_edge(ToolExecutorNode.NAME, LLM_SUBGRAPH_NAME)

    builder_compile = builder.compile(checkpointer=checkpointer)
    display_graph(builder_compile,"graph.png")
    return builder_compile
