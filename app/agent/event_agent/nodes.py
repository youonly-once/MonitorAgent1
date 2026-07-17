"""
Event Agent 的图节点实现模块。

包含 LlmNode（大模型推理节点）和 ConfirmNode（用户确认中断节点）。
所有节点均遵循 LangGraph 节点协议：接收 state 字典，返回更新后的 state 片段。
"""

from langchain_core.messages import message_chunk_to_message
from langgraph.config import get_stream_writer
from langgraph.types import interrupt

class ConfirmNode:
    """
    用户确认节点。

    当 LLM 产生 tool_calls 时，本节点通过 interrupt 暂停图执行，
    等待用户审批。审批结果（approved）将决定后续路由走向。
    """

    def __init__(self, llm_with_tools):
        """
        初始化 ConfirmNode。

        Args:
            llm_with_tools: 已绑定工具的 LLM 实例（当前节点未直接使用，保持接口一致性）。
        """
        pass

    async def __call__(self, state):
        """
        执行用户确认逻辑。

        遍历 LLM 产生的所有 tool_calls，对每个工具调用中断并等待用户审批。

        Args:
            state: 当前图状态，需包含 messages（最后一条为 AIMessage 且含 tool_calls）。

        Returns:
            dict: 包含以下键的状态更新片段：
                - approved: 是否至少有一个工具被批准。
                - tool_calls: 被批准的工具调用列表。
                - total_tool_calls: 所有原始工具调用列表。
                - approval_status: "all" / "partial" / "none" / "no_tools"。
        """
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
    """
    大模型推理节点。

    调用已绑定工具的 LLM，以流式方式处理用户消息，并通过 stream writer
    将中间内容实时推送出去。最终返回聚合后的完整消息。
    """

    def __init__(self, llm_with_tools):
        """
        初始化 LlmNode。

        Args:
            llm_with_tools: 已绑定 MCP 工具的 LLM 实例，支持 astream 流式输出。
        """
        self.llm_with_tools = llm_with_tools

    async def __call__(self, state):
        """
        执行 LLM 流式推理。

        Args:
            state: 当前图状态，需包含 messages 列表。

        Returns:
            dict: 包含 messages 键的状态更新片段，值为聚合后的 AIMessage 列表。
        """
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