"""
Event Agent 的路由模块。

提供条件边（conditional edges）所需的路由函数，根据当前状态决定图的走向。
"""

from langchain_core.messages import SystemMessage,AIMessage
from langgraph.constants import END


""" 判断是否执行工具执行->用户确认  不执行->结束"""
def tool_router(state):
    """
    LLM 节点后的条件路由。

    判断最后一条消息是否包含 tool_calls：
    - 若有，则路由到 "confirm" 节点等待用户审批；
    - 若无，则直接结束流程（END）。

    Args:
        state: 当前图状态，包含 messages 列表。

    Returns:
        str: "confirm" 或 END。
    """
    message=state["messages"][-1]
    if message.tool_calls:
        return "confirm"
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
    approval_status = state.get("approval_status", "none")
    tool_calls = state.get("tool_calls", [])
    # 路由逻辑
    if approval_status in ["all", "partial"] and tool_calls:
        return "tool"
    elif approval_status == "no_tools":
        state["messages"].append(AIMessage(content="没有检测到工具调用，尝试其它方法"))
        return "llm"
    elif approval_status == "none":
        state["messages"].append(
            AIMessage(content="用户拒绝了所有工具调用，请用文字回答用户的问题")
        )
        return "llm"
    else:
        # 兜底逻辑
        return END