"""
Event Agent 的 LangGraph 图构建模块。

将 LLM 子图、确认节点、工具执行节点以及路由函数组装为
完整的状态图，并编译为可执行的 CompiledStateGraph。

图结构固定不变，各节点内部根据依赖是否存在决定是否跳过：
- GroupSelectNode：group_manager 为 None 时跳过（传统模式）
- RetrieverNode：retriever 为 None 时跳过（RAG 工具模式）
- LlmNode：group_manager 为 None 时使用预绑定工具的模型

固定执行流程：
START -> group_select -> retrieval -> llm_subgraph -> [tool_approval_router] -> confirm / END
confirm -> [tool_decision_router] -> tool / END
tool -> group_select -> retrieval -> llm_subgraph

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
    GroupSelectNode,
    RetrieverNode,
    ToolExecutorNode,
)
from .router import (
    LLM_SUBGRAPH_NAME,
    create_tool_approval_router,
    create_tool_decision_router,
)
from .state import EventState

_logger = logging.getLogger(__name__)


def create_event_graph(
    checkpointer,
    prompt_engine,
    llms,
    retriever,
    all_tools=None,
    settings=None,
    use_rag_node=False,
    rerank_service=None,
    group_manager=None,
):
    """
    创建并编译 Event Agent 的状态图。

    图结构固定为：START -> group_select -> retrieval -> llm_subgraph。
    各节点内部根据依赖是否存在决定是否跳过，无需在图构建时做条件分支。

    Args:
        checkpointer: 状态检查点存储器，用于持久化对话状态。
        prompt_engine: 提示词模板引擎实例，用于加载和渲染提示词模板。
        llms: 多模型实例字典，键为模型标识，值为模型实例。
            分组路由模式下为基础模型（不绑工具），传统模式下为已绑定工具的模型。
        retriever: RAG 检索器实例。use_rag_node=False 时传 None，节点自动跳过。
        all_tools: 工具对象列表（MCP + RAG + 通用），供 ToolExecutorNode 执行调用。
            分组路由模式（group_manager 不为 None）下可省略，直接从 group_manager.all_tools 获取。
        settings: 全局配置对象，用于上下文压缩阈值解析（可选）。
        use_rag_node: 是否使用 RAG 节点模式（默认 False，使用工具模式）。
        rerank_service: 重排序服务实例（可选），用于 RetrieverNode 的重排序。
        group_manager: ToolGroupManager 实例（可选）。
            不为 None 时启用分组路由，为 None 时 GroupSelectNode 自动跳过。

    Returns:
        CompiledStateGraph: 编译后的可执行状态图。
    """
    # 统一工具来源：有 group_manager 时以它为准，否则用 all_tools
    if group_manager is not None:
        executor_tools = group_manager.all_tools
    else:
        if all_tools is None:
            raise ValueError("all_tools 不能为空（非分组路由模式下必须传入工具列表）")
        executor_tools = all_tools

    _logger.info(
        "开始构建 Event 图：tools=%d, use_rag_node=%s, models=%d, rerank=%s, group_manager=%s",
        len(executor_tools), use_rag_node, len(llms),
        rerank_service is not None, group_manager is not None,
    )

    builder = StateGraph(EventState)

    # 分组选择节点（始终注册，group_manager 为 None 时内部自动跳过）
    group_select_node = GroupSelectNode(
        group_manager=group_manager,
        llms=llms,
        prompt_engine=prompt_engine,
        settings=settings,
    )
    builder.add_node(GroupSelectNode.NAME, group_select_node)

    # RAG 检索节点（始终注册，use_rag_node=False 时 retriever 传 None 自动跳过）
    retrieval_node = RetrieverNode(
        retriever=retriever if use_rag_node else None,
        prompt_engine=prompt_engine,
        rerank_service=rerank_service,
    )
    builder.add_node(RetrieverNode.NAME, retrieval_node)

    confirm_node = ApproveToolNode(prompt_engine, tools=executor_tools)
    executor_node = ToolExecutorNode(executor_tools)

    # LLM 子图：封装 context_check -> compact(循环) -> prompt -> llm
    # group_manager 可能为 None，LlmNode 内部自动回退到传统模式
    llm_subgraph = create_llm_subgraph(
        prompt_engine=prompt_engine,
        llms=llms,
        settings=settings,
        group_manager=group_manager,
    )

    # 注册所有节点
    builder.add_node(LLM_SUBGRAPH_NAME, llm_subgraph)
    builder.add_node(ApproveToolNode.NAME, confirm_node)
    builder.add_node(ToolExecutorNode.NAME, executor_node)
    _logger.info("主图节点注册完成")

    tool_approve_router = create_tool_approval_router(prompt_engine)
    tool_decision_router = create_tool_decision_router(prompt_engine)

    # 固定入口边：START -> group_select -> retrieval -> llm_subgraph
    builder.add_edge(START, GroupSelectNode.NAME)
    builder.add_edge(GroupSelectNode.NAME, RetrieverNode.NAME)
    builder.add_edge(RetrieverNode.NAME, LLM_SUBGRAPH_NAME)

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

    # 工具执行完成后回到 group_select（固定路径，节点自动跳过无需检索/分组的场景）
    builder.add_edge(ToolExecutorNode.NAME, GroupSelectNode.NAME)
    _logger.info("图边配置完成")

    builder_compile = builder.compile(checkpointer=checkpointer)
    display_graph(builder_compile, "graph.png")
    _logger.info("Event 图编译完成")
    return builder_compile
