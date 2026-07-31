"""
Event Agent 的路由模块。

提供条件边（conditional edges）所需的路由函数，根据当前状态决定图的走向。

RAG 工具模式说明：
- RAG 检索已改为标准工具（通过 create_rag_tool 工厂函数创建）
- LLM 可自主决定何时调用检索工具
- 检索结果以 ToolMessage 形式回流给 LLM
- 所有工具（包括 RAG）走统一的审批与执行流程

重要：路由函数必须是纯函数，只读取 state 并返回路由字符串。
对 state 的任何修改（追加消息等）必须在节点函数中完成并返回，
否则在跨子图边界时不会被 LangGraph 持久化到 checkpoint。

注意：上下文压缩路由已迁移至 llm_graph 子图内部，
本模块仅保留 tool_approval_router / tool_decision_router 和 token 计数工具函数。
"""

from typing import Iterable

from langchain_core.messages import (
    BaseMessage,
    HumanMessage,
    ToolMessage,
)
from langgraph.config import get_stream_writer
from langgraph.constants import END
from tiktoken import get_encoding

from .nodes import ApproveToolNode, NudgeNode, ToolExecutorNode

# 主图中 LLM 子图的节点名称
LLM_SUBGRAPH_NAME = "llm_subgraph"

MAX_RETRY_COUNT = 3
_ENCODER = get_encoding("cl100k_base")


def _message_to_text(msg: BaseMessage) -> str:
    """
    将消息对象规整为可计数的字符串。

    兼容 content 为 str / list[dict] / None 的情况；tool_calls 用简短描述附加。

    Args:
        msg: LangChain BaseMessage 实例。

    Returns:
        str: 用于 token 计数的纯文本。
    """
    content = msg.content
    if isinstance(content, str):
        text = content
    elif isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict):
                parts.append(item.get("text", "") or "")
            else:
                parts.append(str(item))
        text = "".join(parts)
    elif content is None:
        text = ""
    else:
        text = str(content)

    tool_calls = getattr(msg, "tool_calls", None) or []
    if tool_calls:
        names = ",".join(tc.get("name", "?") for tc in tool_calls)
        text = f"{text}\n[tool_calls:{names}]"
    return text


def count_tokens(text: str | Iterable[BaseMessage]) -> int:
    """
    计算文本或消息列表的 token 数。

    Args:
        text: 待计算文本，或 BaseMessage 列表/可迭代对象。

    Returns:
        int: 编码后的 token 数。
    """
    if isinstance(text, str):
        return len(_ENCODER.encode(text))
    return sum(count_tokens(_message_to_text(m)) for m in text)


def create_tool_approval_router(prompt_engine=None):
    """
    创建工具审批路由函数。

    纯路由函数：只读取 state 并返回路由字符串，不修改 state。
    所有 state 修改（追加纠正提示等）由对应节点（NudgeNode）完成。

    路由规则：
    - 有 tool_calls → ApproveToolNode 等待用户审批
    - 无 tool_calls 且最近工具结果为错误且纠正次数未达上限 → NudgeNode 追加重试提示
    - 其他 → END

    Args:
        prompt_engine: 提示词模板引擎实例（保留参数以兼容签名，实际由 NudgeNode 使用）。

    Returns:
        function: 工具审批路由函数。
    """
    def tool_approval_router(state):
        """
        LLM 节点后的条件路由（纯函数）。

        Args:
            state: 当前图状态，包含 messages 列表。

        Returns:
            str: ApproveToolNode.NAME、NudgeNode.NAME 或 END。
        """
        writer = get_stream_writer()
        messages = state["messages"]
        message = messages[-1]
        if message.tool_calls:
            tool_names = [tc.get("name", "?") for tc in message.tool_calls]
            writer(
                f"**[tool_approval_router]** 检测到 {len(message.tool_calls)} 个 "
                f"tool_calls：{tool_names} → 路由到 confirm\n"
            )
            return ApproveToolNode.NAME

        last_tool_idx = None
        for i in range(len(messages) - 1, -1, -1):
            if isinstance(messages[i], ToolMessage):
                last_tool_idx = i
                break

        if last_tool_idx is not None:
            last_tool_msg = messages[last_tool_idx]
            is_error = last_tool_msg.additional_kwargs.get("is_error") is True
            nudge_count = sum(
                1
                for m in messages
                if isinstance(m, HumanMessage)
                and m.additional_kwargs.get("nudge") is True
            )
            if is_error and nudge_count < MAX_RETRY_COUNT:
                writer(
                    f"**[tool_approval_router]** 检测到工具失败后放弃，"
                    f"纠正提示 {nudge_count + 1}/{MAX_RETRY_COUNT} → 路由到 nudge\n"
                )
                return NudgeNode.NAME
            elif is_error:
                writer(
                    f"**[tool_approval_router]** 工具失败但纠正次数已达上限 "
                    f"{MAX_RETRY_COUNT} → 结束流程\n"
                )

        writer("**[tool_approval_router]** 无 tool_calls 且无需重试 → 结束流程\n")
        return END

    return tool_approval_router


def create_tool_decision_router(prompt_engine=None):
    """
    创建确认路由函数。

    纯路由函数：只读取 state 并返回路由字符串，不修改 state。
    所有 state 修改（补充拒绝 ToolMessage、拒绝 HumanMessage）由 ToolExecutorNode 完成。

    路由规则：
    - "all" / "partial" 且存在 tool_calls → ToolExecutorNode（执行工具并处理拒绝补充）
    - "none" → ToolExecutorNode（只补充拒绝 ToolMessage + 拒绝 HumanMessage，不执行工具）
    - 其他 → END（兜底）

    注意：none 分支也路由到 ToolExecutorNode，因为路由函数修改 state 不会被持久化，
    必须由节点返回值才能把拒绝 ToolMessage/HumanMessage 写回 checkpoint。
    ToolExecutorNode 内部会根据 approval_status 判断是否实际执行工具。

    Args:
        prompt_engine: 提示词模板引擎实例（保留参数以兼容签名）。

    Returns:
        function: 确认路由函数。
    """
    def tool_decision_router(state):
        """
        确认节点后的条件路由（纯函数）。

        Args:
            state: 当前图状态，包含 approval_status、tool_calls、total_tool_calls 等。

        Returns:
            str: ToolExecutorNode.NAME 或 END。
        """
        writer = get_stream_writer()
        approval_status = state.get("approval_status", "none")
        tool_calls = state.get("tool_calls", [])
        total_tool_calls = state.get("total_tool_calls", []) or []
        writer(f"**[tool_decision_router]** approval_status={approval_status}, 已批准工具数={len(tool_calls)}\n")

        if approval_status in ["all", "partial"] and tool_calls:
            rejected_count = len(total_tool_calls) - len(tool_calls)
            writer(
                f"**[tool_decision_router]** → 路由到 tool 执行 {len(tool_calls)} 个工具"
                + (f"（补充 {rejected_count} 个拒绝 ToolMessage）" if rejected_count > 0 else "")
                + "\n"
            )
            return ToolExecutorNode.NAME
        elif approval_status == "none":
            writer("**[tool_decision_router]** → 路由到 tool 补充拒绝消息（不执行工具）\n")
            return ToolExecutorNode.NAME
        else:
            writer("**[tool_decision_router]** → 兜底结束流程\n")
            return END

    return tool_decision_router
