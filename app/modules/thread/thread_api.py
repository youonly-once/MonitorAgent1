"""
会话管理 API 路由模块。

提供会话列表、历史消息读取、会话删除等接口。
所有接口均通过 get_current_user 依赖进行身份认证，
并通过 thread_service 校验会话归属权。

会话的创建不在此处提供——由 ChatService 在流式对话结束时惰性创建，
通过 SSE 事件 thread_created 推回前端。
"""

import logging

from dependency_injector.wiring import inject, Provide
from fastapi import APIRouter, Depends, HTTPException

from app.core.container.app_container import AppContainer
from app.modules.auth.auth_models import User
from app.modules.auth.dependencies import get_current_user
from app.modules.chat.chat_service import ChatService
from app.modules.thread.thread_service import ThreadService

router = APIRouter(
    prefix="/agent/threads",
    tags=["Thread"],
)

logger = logging.getLogger(__name__)


@router.get("")
@inject
async def list_threads(
    current_user: User = Depends(get_current_user),
    thread_service: ThreadService = Depends(
        Provide[AppContainer.thread_container.thread_service]
    ),
):
    """
    列出当前用户的所有会话。

    Args:
        current_user: 当前登录用户。
        thread_service: ThreadService 实例。

    Returns:
        list[dict]: 会话列表，按 updated_at 倒序。
    """
    threads = await thread_service.list_threads(current_user.id)
    logger.info("获取会话列表: user=%s, count=%d", current_user.username, len(threads))
    return [
        {
            "id": t.id,
            "title": t.title,
            "created_at": t.created_at.isoformat() if t.created_at else None,
            "updated_at": t.updated_at.isoformat() if t.updated_at else None,
        }
        for t in threads
    ]


@router.get("/{thread_id}/messages")
@inject
async def get_thread_messages(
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
    获取指定会话的全部历史消息。

    流程：
    1. 通过 thread_service 校验 thread 归属当前用户；
    2. 通过 chat_service 从 LangGraph checkpointer 拉取消息；
    3. 转换为前端 ChatMessage 格式返回。

    Args:
        thread_id: 会话 ID。
        current_user: 当前登录用户。
        chat_service: ChatService 实例（读 checkpointer）。
        thread_service: ThreadService 实例（校验属主）。

    Returns:
        list[dict]: 消息列表，每项含 role / content 字段。
    """
    thread = await thread_service.get_thread(thread_id, current_user.id)
    if not thread:
        logger.warning("获取历史消息失败: thread_id=%s, user=%s, 无权访问", thread_id, current_user.username)
        raise HTTPException(status_code=403, detail="无权访问该会话或会话不存在")
    messages = await chat_service.get_thread_messages(thread_id)
    logger.info("获取历史消息: thread_id=%s, user=%s, count=%d", thread_id, current_user.username, len(messages))
    return messages


@router.delete("/{thread_id}")
@inject
async def delete_thread(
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
    删除指定会话。

    双删：
    1. 通过 chat_service 删除 checkpointer 中的消息状态；
    2. 通过 thread_service 删除 auth DB 中的 thread 元数据记录。

    Args:
        thread_id: 会话 ID。
        current_user: 当前登录用户。
        chat_service: ChatService 实例。
        thread_service: ThreadService 实例。

    Returns:
        dict: 操作结果。
    """
    thread = await thread_service.get_thread(thread_id, current_user.id)
    if not thread:
        logger.warning("删除会话失败: thread_id=%s, user=%s, 无权访问", thread_id, current_user.username)
        raise HTTPException(status_code=403, detail="无权访问该会话或会话不存在")

    logger.info("用户 %s 删除会话: thread_id=%s", current_user.username, thread_id)
    # 先删 checkpointer 状态
    await chat_service.delete_thread_state(thread_id)
    # 再删 thread 元数据
    await thread_service.delete_thread(thread_id, current_user.id)
    return {"ok": True}
