"""
Chat 相关 Pydantic Schema。

定义 Chat 请求的数据模型。
"""

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    """
    聊天请求体。

    Attributes:
        msg: 用户输入的消息文本。
        thread_id: 可选的会话 ID。新对话传 None，继续历史会话则传入。
        model_name: 可选的模型名称。指定使用哪个 LLM 模型，留空则使用默认模型。
    """

    msg: str = Field(..., min_length=1, description="用户输入的消息文本")
    thread_id: str | None = Field(None, description="会话 ID，新对话传 None")
    model_name: str | None = Field(None, description="模型名称，留空使用默认模型")
