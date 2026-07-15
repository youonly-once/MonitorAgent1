from typing import TypedDict, Annotated
from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


class EventState(TypedDict):

    # 对话消息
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