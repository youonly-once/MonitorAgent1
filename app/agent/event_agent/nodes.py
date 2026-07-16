from langchain_core.messages import message_chunk_to_message
from langgraph.config import get_stream_writer
from langgraph.types import interrupt

from app.llm.tongyi_llm import get_llm_with_tools
from core.container.mcp_container import McpContainer


async def llm_node(state):
    writer=get_stream_writer()
    writer("进入LLM节点" )

    tools = McpContainer.tool_manager().get_tools()
    llm_with_tools = get_llm_with_tools(tools)

    # 使用 AIMessageChunk 累积（它支持加法操作）
    accumulated = None
    async for chunk in llm_with_tools.astream(state["messages"]):
        if accumulated is None:
            accumulated = chunk
        else:
            accumulated += chunk

        if chunk.content:
            writer(chunk.content)
        final_message = message_chunk_to_message(accumulated)
        data = {
            "messages": [final_message]
        }
        yield data

"""
中断 让用户确认是否执行工具
"""
def confirm_node(state):
    total_tool_calls = state["messages"][-1].tool_calls
    if not total_tool_calls:
        return {
            "approved": False,
            "tool_calls": [],
            "total_tool_calls": [],
            "approval_status": "no_tools"
        }
    approved_tools = []

    for tc in total_tool_calls:
        result = interrupt({
            "type": "tool_confirm",
            "tool": tc,
            "content": f"请确认是否执行工具：{tc['name']}({tc['args']})"
        })

        if result.get("approved", False):
            approved_tools.append(tc)
        else:
            # 用户拒绝，可以选择跳过或中断整个流程
            print(f"工具 {tc['name']} 被拒绝执行")

    return {
        "approved": len(approved_tools) > 0,
        "tool_calls": approved_tools,  # 只包含批准的工具
        "total_tool_calls": total_tool_calls,  # 所有工具（用于比较）
        "approval_status": "partial" if 0 < len(approved_tools) < len(total_tool_calls) else "all" if len(
            approved_tools) == len(total_tool_calls) else "none"
    }