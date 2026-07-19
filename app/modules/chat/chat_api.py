"""
Chat 相关 API 路由模块。

仅提供对话相关的接口：单次对话、流式对话、中断恢复。
会话管理（列表、历史、删除）已移至 modules/thread/thread_api.py。

所有端点均通过 dependency_injector 注入 ChatService / ThreadService 实例，
并通过 get_current_user 依赖进行身份认证。
"""

import threading

from dependency_injector.wiring import inject, Provide
from fastapi import APIRouter, Depends, HTTPException
from langchain_core.messages import HumanMessage
from langgraph.types import Command

from core.container.app_container import AppContainer
from modules.auth.auth_models import User
from modules.auth.dependencies import get_current_user
from modules.chat.chat_service import ChatService
from modules.thread.thread_service import ThreadService

router = APIRouter(
    prefix="/agent",
    tags=["Agent"],
)


@inject
@router.get("/chat", response_model=list | str)
async def chat(
    msg: str,
    thread_id: str | None = None,
    current_user: User = Depends(get_current_user),
    chat_service: ChatService = Depends(
        Provide[AppContainer.chat_container.chat_service]
    ),
    thread_service: ThreadService = Depends(
        Provide[AppContainer.thread_container.thread_service]
    ),
):
    """
    单次对话接口。

    Args:
        msg: 用户输入的消息文本。
        thread_id: 可选的会话 ID。未传则使用 user_id 作为 thread_id（兼容旧行为）。
        current_user: 当前登录用户（由鉴权依赖注入）。
        chat_service: ChatService 实例。
        thread_service: ThreadService 实例（用于 thread_id 属主校验）。

    Returns:
        list | str: 中断信息列表或 LLM 文本回复。
    """
    print(threading.current_thread())
    tid = thread_id or current_user.id
    if thread_id:
        thread = await thread_service.get_thread(thread_id, current_user.id)
        if not thread:
            raise HTTPException(status_code=403, detail="无权访问该会话或会话不存在")
    result = await chat_service.agent_invoke(tid, HumanMessage(content=msg))
    if "__interrupt__" in result:
        return (result["__interrupt__"][-1]).value["tool"]
    return result["messages"][-1].content


@router.get("/chat-stream")
@inject
async def chat_stream(
    msg: str,
    thread_id: str | None = None,
    current_user: User = Depends(get_current_user),
    chat_service: ChatService = Depends(
        Provide[AppContainer.chat_container.chat_service]
    ),
    thread_service: ThreadService = Depends(
        Provide[AppContainer.thread_container.thread_service]
    ),
):
    """
    流式对话接口。

    支持 ChatGPT 式惰性会话创建：thread_id 留空时由后端生成新会话，
    流结束后通过 `event: thread_created` 事件回传给前端。

    Args:
        msg: 用户输入的消息文本。
        thread_id: 可选的会话 ID。新对话留空，继续历史会话则传入。
        current_user: 当前登录用户。
        chat_service: ChatService 实例。
        thread_service: ThreadService 实例（用于 thread_id 属主校验）。

    Returns:
        StreamingResponse: SSE 流式响应。
    """
    print(threading.current_thread())
    # 若传了 thread_id，需校验属主
    if thread_id:
        thread = await thread_service.get_thread(thread_id, current_user.id)
        if not thread:
            raise HTTPException(status_code=403, detail="无权访问该会话或会话不存在")
    return await chat_service.agent_stream_messages(current_user.id, msg, thread_id)


@router.get("/resume")
@inject
async def resume(
    approved: bool,
    thread_id: str,
    current_user: User = Depends(get_current_user),
    chat_service: ChatService = Depends(
        Provide[AppContainer.chat_container.chat_service]
    ),
    thread_service: ThreadService = Depends(
        Provide[AppContainer.thread_container.thread_service]
    ),
):
    """
    恢复被中断的 Agent 流程。

    Args:
        approved: 用户是否批准执行 pending 的工具。
        thread_id: 会话 ID（必传，需属当前用户）。
        current_user: 当前登录用户。
        chat_service: ChatService 实例。
        thread_service: ThreadService 实例（用于权限校验）。

    Returns:
        StreamingResponse: SSE 流式响应。
    """
    thread = await thread_service.get_thread(thread_id, current_user.id)
    if not thread:
        raise HTTPException(status_code=403, detail="无权访问该会话或会话不存在")

    config = {
        "configurable": {
            "thread_id": thread_id
        }
    }
    result = chat_service.graph.astream(
        Command(resume={"approved": approved}),
        config,
        stream_mode=["messages", "custom"]
    )
    return await chat_service.agent_stream_output(result, thread_id)
