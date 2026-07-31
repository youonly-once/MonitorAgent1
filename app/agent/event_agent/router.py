"""
Event Agent 的路由模块。

提供条件边（conditional edges）所需的路由函数，根据当前状态决定图的走向。
支持提示词模板引擎，用于动态生成重试提示等消息。

RAG 工具模式说明：
- RAG 检索已改为标准工具（通过 create_rag_tool 工厂函数创建）
- LLM 可自主决定何时调用检索工具
- 检索结果以 ToolMessage 形式回流给 LLM
- 所有工具（包括 RAG）走统一的审批与执行流程

注意：上下文压缩路由已迁移至 llm_graph 子图内部，
本模块仅保留 tool_router / confirm_router 和 token 计数工具函数。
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

from .nodes import ApproveToolNode, ToolExecutorNode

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
    创建工具审批路由函数，支持提示词模板。

    所有工具（包括 RAG 检索工具和 MCP 工具）走统一审批流程：
    - 有 tool_calls → 路由到 ApproveToolNode 等待用户审批
    - 无 tool_calls → 检测工具失败重试或结束流程

    Args:
        prompt_engine: 提示词模板引擎实例。

    Returns:
        function: 工具审批路由函数。
    """
    def tool_approval_router(state):
        """
        LLM 节点后的条件路由。

        判断最后一条消息是否包含 tool_calls：
        - 若有，则路由到 ApproveToolNode 等待用户审批；
        - 若无，则检测是否存在"工具失败后放弃"的情况：
          若最近一条 ToolMessage 为错误结果，且累计纠正次数未超过 MAX_RETRY_COUNT，
          则追加一条 HumanMessage 推动模型重新尝试，并路由回 llm_subgraph；否则结束流程（END）。

        Args:
            state: 当前图状态，包含 messages 列表。

        Returns:
            str: ApproveToolNode.NAME、LLM_SUBGRAPH_NAME 或 END。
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
            is_error = (
                last_tool_msg.additional_kwargs.get("is_error") is True
            )
            nudge_count = sum(
                1
                for m in messages
                if isinstance(m, HumanMessage)
                and m.additional_kwargs.get("nudge") is True
            )
            if is_error and nudge_count < MAX_RETRY_COUNT:
                if prompt_engine:
                    try:
                        content = prompt_engine.render("tool/retry.txt", {})
                    except Exception as e:
                        writer(f"[tool_router] 模板渲染失败，使用默认提示词：{e}\n")
                        content = (
                            "你刚才的工具调用失败了，但当前回复没有包含新的工具调用。"
                            "请要么用修正后的参数重新调用工具，要么向用户明确说明无法完成的原因，"
                            '不要只说"换一种方式"却不实际行动。'
                        )
                else:
                    content = (
                        "你刚才的工具调用失败了，但当前回复没有包含新的工具调用。"
                        "请要么用修正后的参数重新调用工具，要么向用户明确说明无法完成的原因，"
                        '不要只说"换一种方式"却不实际行动。'
                    )
                messages.append(HumanMessage(
                    content=content,
                    additional_kwargs={"nudge": True},
                ))
                writer(
                    f"**[tool_approval_router]** 检测到工具失败后放弃，"
                    f"已发纠正提示 {nudge_count + 1}/{MAX_RETRY_COUNT} → 路由回 llm_subgraph\n"
                )
                return LLM_SUBGRAPH_NAME
            elif is_error:
                writer(
                    f"**[tool_approval_router]** 工具失败但纠正次数已达上限 "
                    f"{MAX_RETRY_COUNT} → 结束流程\n"
                )

        writer("**[tool_approval_router]** 无 tool_calls 且无需重试 → 结束流程\n")
        return END

    return tool_approval_router


def _build_rejected_tool_messages(total_tool_calls, approved_tool_calls):
    """
    为被用户拒绝的工具调用构造对应的 ToolMessage。

    保证 AIMessage.tool_calls 与 ToolMessage 一一对应（按 tool_call_id 配对），
    避免缺少工具响应导致模型 API 报错（如 OpenAI 的 'messages[].tool_calls ...
    expected to have tool responses' 错误）。

    Args:
        total_tool_calls: LLM 原始生成的全部工具调用列表。
        approved_tool_calls: 经用户批准的工具调用列表。

    Returns:
        list[ToolMessage]: 被拒绝工具调用对应的 ToolMessage 列表，content 描述拒绝原因。
    """
    approved_ids = {tc.get("id") for tc in approved_tool_calls if tc.get("id")}
    return [
        ToolMessage(
            content="用户已拒绝执行此工具调用，请改用文字回答或采用其它方式。",
            tool_call_id=tc["id"],
            name=tc.get("name", "unknown"),
        )
        for tc in total_tool_calls
        if tc.get("id") and tc.get("id") not in approved_ids
    ]


def create_tool_decision_router(prompt_engine=None):
    """
    创建确认路由函数，支持提示词模板。

    Args:
        prompt_engine: 提示词模板引擎实例。

    Returns:
        function: 确认路由函数。
    """
    def tool_decision_router(state):
        """
        确认节点后的条件路由。

        根据用户审批状态决定后续走向：
        - "all" / "partial" 且存在 tool_calls -> "tool" 节点执行工具；
          被拒绝的工具调用会先补充拒绝 ToolMessage，保证 tool_call↔tool_message 配对完整。
        - "none" -> 为全部 tool_calls 补充拒绝 ToolMessage 后追加 HumanMessage 提示改用文字回答，
          再路由回 "llm_subgraph"；
        - 其他 -> END（兜底）。

        Args:
            state: 当前图状态，包含 approval_status、tool_calls、total_tool_calls、messages 等。

        Returns:
            str: "tool"、"llm_subgraph" 或 END。
        """
        writer = get_stream_writer()
        approval_status = state.get("approval_status", "none")
        tool_calls = state.get("tool_calls", [])
        total_tool_calls = state.get("total_tool_calls", []) or []
        writer(f"**[tool_decision_router]** approval_status={approval_status}, 已批准工具数={len(tool_calls)}\n")
        if approval_status in ["all", "partial"] and tool_calls:
            # 为被拒绝的工具调用补充 ToolMessage，保持 tool_call↔tool_message 配对完整
            rejected_msgs = _build_rejected_tool_messages(total_tool_calls, tool_calls)
            if rejected_msgs:
                state["messages"].extend(rejected_msgs)
                writer(
                    f"**[tool_decision_router]** 已为 {len(rejected_msgs)} 个被拒绝的工具补充 ToolMessage\n"
                )
            writer(f"**[tool_decision_router]** → 路由到 tool 执行 {len(tool_calls)} 个工具\n")
            return ToolExecutorNode.NAME
        elif approval_status == "none":
            # 为全部被拒绝的工具调用补充 ToolMessage，保持 tool_call↔tool_message 配对完整
            rejected_msgs = _build_rejected_tool_messages(total_tool_calls, [])
            state["messages"].extend(rejected_msgs)
            state["messages"].append(
                HumanMessage(content="用户拒绝了所有工具调用，请用文字回答用户的问题。如无其它工具可用，请给出解决思路。")
            )
            writer("**[tool_decision_router]** → 路由回 llm_subgraph（用户全部拒绝）\n")
            return LLM_SUBGRAPH_NAME
        else:
            writer("**[tool_decision_router]** → 兜底结束流程\n")
            return END

    return tool_decision_router

