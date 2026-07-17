from langchain_core.messages import message_chunk_to_message
from langgraph.config import get_stream_writer
from langgraph.types import interrupt

class ConfirmNode:

    def __init__(self, llm_with_tools):
       pass

    async def __call__(self, state):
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
class LlmNode:

    def __init__(self, llm_with_tools):
        self.llm_with_tools = llm_with_tools

    async def __call__(self, state):
        writer = get_stream_writer()
        writer("进入LLM节点")

        accumulated = None
        async for chunk in self.llm_with_tools.astream(state["messages"]):
            if accumulated is None:
                accumulated = chunk
            else:
                accumulated += chunk

            if chunk.content:
                writer(chunk.content)

        final_message = message_chunk_to_message(accumulated)
        return {
            "messages": [final_message]
        }