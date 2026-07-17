"""
Event Agent 的路由模块。

提供条件边（conditional edges）所需的路由函数，根据当前状态决定图的走向。
"""

from langchain_core.messages import SystemMessage, AIMessage, ToolMessage
from langgraph.config import get_stream_writer
from langgraph.constants import END

# 最大重试次数，避免 LLM 循环调用浪费 token
MAX_RETRY_COUNT = 3


""" 判断是否执行工具执行->用户确认  不执行->结束"""
def tool_router(state):
    """
    LLM 节点后的条件路由。

    判断最后一条消息是否包含 tool_calls：
    - 若有，则路由到 "confirm" 节点等待用户审批；
    - 若无，则检测是否存在"工具失败后放弃"的情况：
      若最近一条 ToolMessage 为错误结果，且累计纠正次数未超过 MAX_RETRY_COUNT，
      则追加一条 SystemMessage 推动模型重新尝试，并路由回 "llm"；否则结束流程（END）。

    Args:
        state: 当前图状态，包含 messages 列表。

    Returns:
        str: "confirm"、"llm" 或 END。
    """
    writer = get_stream_writer()
    messages = state["messages"]
    message = messages[-1]
    if message.tool_calls:
        tool_names = [tc.get("name", "?") for tc in message.tool_calls]
        writer(f"[tool_router] 检测到 {len(message.tool_calls)} 个 tool_calls：{tool_names} → 路由到 confirm\n")
        return "confirm"

    # 检测"工具失败后放弃"：LLM 说要换种方式却没实际调用工具
    # 从后往前找最近一条 ToolMessage
    last_tool_idx = None
    for i in range(len(messages) - 1, -1, -1):
        if isinstance(messages[i], ToolMessage):
            last_tool_idx = i
            break

    if last_tool_idx is not None:
        last_tool_msg = messages[last_tool_idx]
        is_error = (
            "执行失败" in last_tool_msg.content
            or "不存在" in last_tool_msg.content
        )
        # 统计已发出的纠正提示次数，达到上限则不再重试，避免无限循环浪费 token
        nudge_count = sum(
            1 for m in messages
            if isinstance(m, SystemMessage) and "重新调用工具" in m.content
        )
        if is_error and nudge_count < MAX_RETRY_COUNT:
            messages.append(SystemMessage(
                content="你刚才的工具调用失败了，但当前回复没有包含新的工具调用。"
                        "请要么用修正后的参数重新调用工具，要么向用户明确说明无法完成的原因，"
                        "不要只说\"换一种方式\"却不实际行动。"
            ))
            writer(f"[tool_router] 检测到工具失败后放弃，已发纠正提示 {nudge_count + 1}/{MAX_RETRY_COUNT} → 路由回 llm\n")
            return "llm"
        elif is_error:
            writer(f"[tool_router] 工具失败但纠正次数已达上限 {MAX_RETRY_COUNT} → 结束流程\n")

    writer("[tool_router] 无 tool_calls 且无需重试 → 结束流程\n")
    return END


""" 判断用户是否批准执行工具，判断是否需要执行"""
def confirm_router(state):
    """
    确认节点后的条件路由。

    根据用户审批状态决定后续走向：
    - "all" / "partial" 且存在 tool_calls -> "tool" 节点执行工具；
    - "no_tools" -> "llm" 节点，提示未检测到工具调用；
    - "none" -> "llm" 节点，提示用户拒绝并改用文字回答；
    - 其他 -> END（兜底）。

    Args:
        state: 当前图状态，包含 approval_status、tool_calls、messages 等。

    Returns:
        str: "tool"、"llm" 或 END。
    """
    writer = get_stream_writer()
    approval_status = state.get("approval_status", "none")
    tool_calls = state.get("tool_calls", [])
    writer(f"[confirm_router] approval_status={approval_status}, 已批准工具数={len(tool_calls)}\n")
    # 路由逻辑
    if approval_status in ["all", "partial"] and tool_calls:
        writer(f"[confirm_router] → 路由到 tool 执行 {len(tool_calls)} 个工具\n")
        return "tool"
    elif approval_status == "no_tools":
        state["messages"].append(AIMessage(content="没有检测到工具调用，尝试其它方法"))
        writer("[confirm_router] → 路由回 llm（无工具调用）\n")
        return "llm"
    elif approval_status == "none":
        state["messages"].append(
            AIMessage(content="用户拒绝了所有工具调用，请用文字回答用户的问题")
        )
        writer("[confirm_router] → 路由回 llm（用户全部拒绝）\n")
        return "llm"
    else:
        # 兜底逻辑
        writer("[confirm_router] → 兜底结束流程\n")
        return END