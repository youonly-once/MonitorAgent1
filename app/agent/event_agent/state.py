"""
Event Agent 的状态定义模块。

使用 TypedDict 定义图的状态结构，确保各节点对 state 的读写具备类型约束。
"""

from typing import TypedDict, Annotated
from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


class EventState(TypedDict):
    """
    Event Agent 的状态结构。

    Attributes:
        messages: 对话消息列表，使用 add_messages 归约器实现自动追加。
        tool_calls: 经用户批准后的工具调用列表。
        total_tool_calls: LLM 原始生成的所有工具调用列表。
        approved: 是否存在至少一个被批准的工具调用。
        approval_status: 审批结果分类，取值为 "all" / "partial" / "none" / "no_tools"。
        pending_tool: 当前等待用户确认的工具名称（可选）。
        context: RAG 检索并格式化后的上下文字符串。
        model_name: 当前对话使用的模型名称（可选，为空时使用默认模型）。
    """

    # 对话消息
    messages:Annotated[
        list[AnyMessage],
        add_messages
    ]
    tool_calls: list  # 批准的工具
    total_tool_calls: list  # 所有工具
    approved: bool
    approval_status: str  # "all" / "partial" / "none" / "no_tools"
    # 等待用户确认的工具
    pending_tool:str | None
    # 检索上下文
    context: str
    usage: dict
    # 模型名称（支持多模型切换）
    model_name: str | None