from typing import TypedDict, Annotated
from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


class EventState(TypedDict):

    # 对话消息
    messages:Annotated[
        list[AnyMessage],
        add_messages
    ]

    # 等待用户确认的工具
    pending_tool:str | None

    # 用户确认结果
    approved:bool | None