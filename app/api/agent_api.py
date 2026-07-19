"""
Agent 相关 API 路由模块。

提供对话、流式对话以及中断恢复等 RESTful 接口。
所有端点均通过 dependency_injector 注入 AgentService 实例，
并通过 get_current_user 依赖进行身份认证。
"""

import sys
import threading
from dependency_injector.wiring import inject, Provide

from fastapi import APIRouter, Depends
from langchain_core.messages import HumanMessage
from langgraph.types import Command
from starlette.responses import StreamingResponse

from auth.dependencies import get_current_user
from auth.models import User
from core.container.app_container import AppContainer

router = APIRouter(
    prefix="/agent",
    tags=["Agent"],
)

@inject
@router.get("/chat", response_model=list|str)
async def chat(
    msg: str,
    current_user: User = Depends(get_current_user),
    service=Provide[
        AppContainer.agent_container.agent_service
    ],
):
    """
    单次对话接口。

    接收用户消息，调用 LangGraph 执行一次完整的推理流程。
    如果流程被中断（如需要工具确认），则返回中断内容；
    否则返回 LLM 的文本回复。

    Args:
        msg: 用户输入的消息文本。
        current_user: 当前登录用户（由鉴权依赖注入）。
        service: 通过 DI 注入的 AgentService 实例。

    Returns:
        list | str: 中断信息列表或 LLM 文本回复。
    """
    print(threading.current_thread())
    result = await service.agent_invoke(current_user.id, HumanMessage(content=msg))
    if "__interrupt__" in result:
        return (result["__interrupt__"][-1]).value["tool"]
    return result["messages"][-1].content


"""
inject一定要在下方 否则注入不成功
"""
@router.get("/chat-stream")
@inject
async def chat_stream(
    msg: str,
    current_user: User = Depends(get_current_user),
    service=Provide[
        AppContainer.agent_container.agent_service
    ],
):
    """
    流式对话接口。

    接收用户消息后，以 SSE（Server-Sent Events）形式流式返回 LLM 的输出内容。

    Args:
        msg: 用户输入的消息文本。
        current_user: 当前登录用户（由鉴权依赖注入）。
        service: 通过 DI 注入的 AgentService 实例。

    Returns:
        StreamingResponse: SSE 流式响应。
    """
    print(threading.current_thread())
    return await service.agent_stream_messages(current_user.id, msg)


@router.get("/resume")
@inject
async def resume(
    approved: bool,
    current_user: User = Depends(get_current_user),
    service=Provide[
        AppContainer.agent_container.agent_service
    ],
):
    """
    恢复被中断的 Agent 流程。

    当之前的对话因需要用户确认而中断时，调用此接口传入用户审批结果，
    继续执行后续的工具调用或推理流程。

    Args:
        approved: 用户是否批准执行 pending 的工具。
        current_user: 当前登录用户（由鉴权依赖注入）。
        service: 通过 DI 注入的 AgentService 实例。

    Returns:
        StreamingResponse: SSE 流式响应，包含恢复后的执行结果。
    """
    config = {
        "configurable": {
            "thread_id": current_user.id
        }
    }
    result = service.graph.astream(
        Command(resume={"approved": approved}),
        config,
        stream_mode=["messages", "custom"]
    )
    return await service.agent_stream_output(result, current_user.id)
