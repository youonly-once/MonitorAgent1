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
            注意：压缩逻辑**不再删除**任何原始消息，messages 始终保持完整历史。
        tool_calls: 经用户批准后的工具调用列表。
        total_tool_calls: LLM 原始生成的所有工具调用列表。
        approved: 是否存在至少一个被批准的工具调用。
        approval_status: 审批结果分类，取值为 "all" / "partial" / "none" / "no_tools"。
        pending_tool: 当前等待用户确认的工具名称（可选）。
        context: RAG 检索并格式化后的上下文字符串。
        model_name: 当前对话使用的模型名称（可选，为空时使用默认模型）。
        usage: 上一轮模型的 token 使用情况（input_tokens/output_tokens/total_tokens）。
        compressed_summary: 上下文压缩后的历史摘要文本（单独存储，不混入 messages）。
            增量压缩策略：只合并"滑出保留窗口的新消息"，不重复处理已压缩的历史。
        last_compacted_index: 上次压缩时摘要已覆盖到 messages 中的索引位置。
            - 初始值为 -1，表示尚未压缩过。
            - 值为 N 表示 messages[0..N] 已在 compressed_summary 中。
            - 压缩节点每次只处理 messages[last_compacted_index+1 .. keep_start-1]，
              即"自上次压缩后新滑出保留窗口的消息"。
            - 保证：摘要 + 保留窗口 = 完整历史，传给模型的消息永不丢失。
    """

    # 对话消息（完整历史，永不删除；压缩仅通过 compressed_summary 生效）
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
    # 上下文压缩摘要（单独字段，避免破坏 checkpoint 消息完整性）
    compressed_summary: str
    # 上次压缩已覆盖到的消息索引（增量压缩进度）
    last_compacted_index: int