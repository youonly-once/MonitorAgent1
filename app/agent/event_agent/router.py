from langchain_core.messages import SystemMessage,AIMessage
from langgraph.constants import END


""" 判断是否执行工具执行->用户确认  不执行->结束"""
def tool_router(state):
    message=state["messages"][-1]
    if message.tool_calls:
        return "confirm"
    return END


""" 判断用户是否批准执行工具，判断是否需要执行"""
def confirm_router(state):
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