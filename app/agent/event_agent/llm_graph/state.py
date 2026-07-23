"""
Event Agent 的状态定义模块。

使用 TypedDict 定义图的状态结构，确保各节点对 state 的读写具备类型约束。
"""

from typing import Annotated
from typing import TypedDict, Optional

from langchain_core.messages import AnyMessage
from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages


class LLMSubState(TypedDict):
    """
    LLM 子图的状态结构。

    与 EventState 共享的字段（自动同步）：
    - messages: 对话消息列表，使用 add_messages 归约器与主图保持一致。
    - model_name: 当前对话使用的模型名称。
    - context: RAG 检索上下文（由主图 retrieval_node 写入）。
    - usage: 上一轮模型的 token 使用情况。

    子图内部字段（不与主图同步）：
    - prompt_key: 当前使用的提示词模板标识。
    - token_count: 当前消息列表的 token 数估算。
    - need_compress: 是否需要触发上下文压缩。
    - system_prompt: 由 PromptNode 渲染后的系统提示词。
    - response: LLM 节点产出的最终响应消息。
    """

    # ===== 共享字段（与 EventState 同步） =====
    messages: Annotated[
        list[AnyMessage],
        add_messages
    ]
    model_name: str | None
    context: str
    usage: dict

    # ===== 子图内部字段 =====
    # 当前节点使用的 prompt 模板标识
    prompt_key: str
    # Context 信息
    token_count: int
    need_compress: bool
    # 当前渲染后的系统提示词
    system_prompt: str
    # 输出
    response: Optional[BaseMessage]