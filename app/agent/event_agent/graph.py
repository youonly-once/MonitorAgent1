"""
Event Agent 的 LangGraph 图构建模块。

将 LLM 子图、确认节点、工具执行节点以及路由函数组装为
完整的状态图，并编译为可执行的 CompiledStateGraph。

## RAG 工具模式（当前默认）
RAG 检索已改为标准工具，由 LLM 自主决定何时调用。
所有工具（包括 RAG 和 MCP）走统一的审批与执行流程。

图的执行流程：
START -> llm_subgraph -> [tool_approval_router] -> confirm / END
confirm -> [tool_decision_router] -> tool / END
tool -> llm_subgraph

## RAG 节点模式（备选）
RetrieverNode 已保留作为备选路径，可按需切换。
如需启用节点模式，将入口改为 RetrieverNode.NAME 即可。

LLM 子图内部封装了上下文压缩循环：
prompt -> context_check -> [compress_router] -> compact_node(循环) / llm -> END
提示词在子图入口渲染一次，context_check 与 llm 均从 state 读取，避免重复渲染。
主图通过共享字段（messages、model_name、context、usage）与子图自动同步状态。

支持多模型配置：
- llms 字典传入子图，由 LlmNode 根据 state["model_name"] 动态选择模型
- ContextCompactNode 使用同一份 llms 对历史消息进行摘要压缩
- 默认模型作为回退选项
"""

import logging

from langgraph.constants import START, END
from langgraph.graph import StateGraph

from app.utils.image_util import display_graph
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

logger = logging.getLogger(__name__)


def create_event_graph(
    mcp_tools,
    checkpointer,
    prompt_engine,
    llms,
    retriever,
    settings=None,
    use_rag_node=False,
    rerank_service=None,
):
    """
    创建并编译 Event Agent 的状态图。

    Args:
        mcp_tools: 所有工具对象列表（MCP + RAG），供 ToolExecutorNode 执行调用。
        checkpointer: 状态检查点存储器，用于持久化对话状态。
        prompt_engine: 提示词模板引擎实例，用于加载和渲染提示词模板。
        llms: 多模型实例字典，键为模型标识，值为已绑定工具的模型实例。
        retriever: RAG 检索器实例（保留用于 RetrieverNode 备选路径）。
        settings: 全局配置对象，用于上下文压缩阈值解析（可选）。
        use_rag_node: 是否使用 RetrieverNode 节点模式（默认 False，使用工具模式）。
        rerank_service: 重排序服务实例（可选），用于 RetrieverNode 的重排序。

    Returns:
        CompiledStateGraph: 编译后的可执行状态图。
    """
    logger.info(
        "开始构建 Event 图: tools=%d, use_rag_node=%s, models=%d, rerank=%s",
        len(mcp_tools), use_rag_node, len(llms),
        rerank_service is not None,
    )

    builder = StateGraph(EventState)

    # 主图节点
    retrieval_node = RetrieverNode(
        retriever=retriever,
        prompt_engine=prompt_engine,
        rerank_service=rerank_service,
    )
    confirm_node = ApproveToolNode(prompt_engine, tools=mcp_tools)
    executor_node = ToolExecutorNode(mcp_tools)

    # LLM 子图：封装 context_check -> compact(循环) -> prompt -> llm
    llm_subgraph = create_llm_subgraph(
        prompt_engine=prompt_engine,
        llms=llms,
        settings=settings,
    )
    logger.info("LLM 子图创建完成")

    # 注册所有节点
    builder.add_node(RetrieverNode.NAME, retrieval_node)
    builder.add_node(LLM_SUBGRAPH_NAME, llm_subgraph)
    builder.add_node(ApproveToolNode.NAME, confirm_node)
    builder.add_node(ToolExecutorNode.NAME, executor_node)
    logger.info("主图节点注册完成")

    tool_approve_router = create_tool_approval_router(prompt_engine)
    tool_decision_router = create_tool_decision_router(prompt_engine)

    if use_rag_node:
        # 节点模式：先检索再进入 LLM
        builder.add_edge(START, RetrieverNode.NAME)
        builder.add_edge(RetrieverNode.NAME, LLM_SUBGRAPH_NAME)
        logger.info("图边配置: START -> %s -> %s (RAG 节点模式)", RetrieverNode.NAME, LLM_SUBGRAPH_NAME)
    else:
        # 工具模式（默认）：LLM 自主决定是否调用检索工具
        builder.add_edge(START, LLM_SUBGRAPH_NAME)
        logger.info("图边配置: START -> %s (工具模式)", LLM_SUBGRAPH_NAME)

    # LLM 子图输出后，根据是否有 tool_calls 决定走向
    builder.add_conditional_edges(
        LLM_SUBGRAPH_NAME,
        tool_approve_router,
        {
            ApproveToolNode.NAME: ApproveToolNode.NAME,
            END: END,
        },
    )

    # 确认节点后根据审批结果决定走向（all/partial/none 都路由到 tool 节点）
    builder.add_conditional_edges(
        ApproveToolNode.NAME,
        tool_decision_router,
        {
            ToolExecutorNode.NAME: ToolExecutorNode.NAME,
            END: END,
        },
    )

    # 工具执行完成后回到 LLM 子图
    builder.add_edge(ToolExecutorNode.NAME, LLM_SUBGRAPH_NAME)
    logger.info("图边配置完成")

    builder_compile = builder.compile(checkpointer=checkpointer)
    display_graph(builder_compile, "graph.png")
    logger.info("Event 图编译完成")
    return builder_compile
