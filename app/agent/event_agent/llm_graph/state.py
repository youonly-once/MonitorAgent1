"""
Event Agent 的状态定义模块。

使用 TypedDict 定义图的状态结构，确保各节点对 state 的读写具备类型约束。
"""

from typing import Annotated
from typing import TypedDict, Optional

from langchain_core.messages import AnyMessage
from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages


class LLMSubState(TypedDict):
    """
    LLM 子图的状态结构。

    与 EventState 共享的字段（自动同步）：
    - messages: 对话消息列表，使用 add_messages 归约器与主图保持一致。
    - model_name: 当前对话使用的模型名称。
    - context: RAG 检索上下文（由主图 retrieval_node 写入）。
    - usage: 上一轮模型的 token 使用情况。
    - compressed_summary: 上下文压缩摘要（与主图同步，压缩结果自动回写主图）。
    - last_compacted_index: 上次压缩已覆盖的消息索引（增量压缩进度，与主图同步）。
    - selected_groups: 当前已激活的工具分组名称列表（与主图同步）。
    - group_selection_phase: 是否处于分组选择阶段（与主图同步）。
    - extra_tool_names: 跨组搜索动态激活的工具名列表（与主图同步）。

    子图内部字段（不与主图同步）：
    - prompt_key: 当前使用的提示词模板标识。
    - token_count: 当前参与 LLM 调用的 token 数估算（含摘要 + 保留消息，不含完整历史）。
    - need_compress: 是否需要触发上下文压缩（token 超阈值）。
    - has_overflow: 是否有新滑出保留窗口的消息需要并入摘要（增量压缩）。
    - system_prompt: 由 PromptNode 渲染后的系统提示词。
    - response: LLM 节点产出的最终响应消息。
    """

    # ===== 共享字段（与 EventState 同步） =====
    messages: Annotated[
        list[AnyMessage],
        add_messages
    ]
    model_name: str | None
    context: str
    usage: dict
    # 压缩摘要（与主图共享；子图 compact_node 写回 → 自动同步主图）
    compressed_summary: str
    # 增量压缩进度（与主图共享）
    last_compacted_index: int
    # 工具分组路由（与主图共享）
    selected_groups: list
    # 是否使用工具
    use_tool: bool
    group_selection_phase: bool
    # 跨组搜索动态激活的工具名（与主图共享）
    extra_tool_names: list

    # ===== 子图内部字段 =====
    # 当前节点使用的 prompt 模板标识
    prompt_key: str
    # 传给 LLM 的有效 token 估算（摘要 + 最近 keep_last 条消息 + 系统提示 + 上下文 + 输出预留）
    token_count: int
    # token 超阈值时触发压缩
    need_compress: bool
    # 当前渲染后的系统提示词
    system_prompt: str
    # 输出
    response: Optional[BaseMessage]