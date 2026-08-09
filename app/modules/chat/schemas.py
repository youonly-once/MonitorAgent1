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
        custom_mode: 是否启用 custom 模式（显示工具执行中间状态）。
            普通用户即使传 True，后端也会忽略。
    """

    msg: str = Field(..., min_length=1, description="用户输入的消息文本")
    thread_id: str | None = Field(None, description="会话 ID，新对话传 None")
    model_name: str | None = Field(None, description="模型名称，留空使用默认模型")
    custom_mode: bool = Field(False, description="是否启用 custom 模式（仅管理员有效）")


class StopRequest(BaseModel):
    """
    停止任务请求体。

    Attributes:
        thread_id: 要停止的会话 ID。
    """

    thread_id: str = Field(..., min_length=1, description="会话 ID")


class ResumeRequest(BaseModel):
    """
    中断恢复请求体（批量审批）。

    Attributes:
        thread_id: 会话 ID。
        approved_indices: 被批准执行的工具索引列表（对应 interrupt 中 tools 数组的 index 字段）。
            空列表表示全部拒绝。
        model_name: 模型名称，留空使用默认模型。
        custom_mode: 是否启用 custom 模式（仅管理员有效）。
    """

    thread_id: str = Field(..., min_length=1, description="会话 ID")
    approved_indices: list[int] = Field(
        default_factory=list,
        description="被批准执行的工具索引列表，空列表表示全部拒绝",
    )

    model_name: str | None = Field(None, description="模型名称，留空使用默认模型")
    custom_mode: bool = Field(False, description="是否启用 custom 模式（仅管理员有效）")
