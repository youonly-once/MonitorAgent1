"""
会话管理服务模块。

负责会话（Thread）的元数据 CRUD，与 LangGraph checkpointer 的消息存储分工：
- ThreadService：管理会话元数据（标题、归属、时间戳）存于 auth DB
- ChatService：管理对话消息状态，存于 checkpointer

之所以从 AuthService 中抽离：
- 会话不是认证概念，是独立的业务实体
- AuthService 职责应聚焦于用户认证与 Token 管理
- ChatService 本应依赖 ThreadService（业务同源），而非跨模块依赖 AuthService
"""

import logging
import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.modules.thread.thread_models import Thread

_logger = logging.getLogger(__name__)


class ThreadService:
    """
    会话管理服务类。

    提供会话的创建、查询、列表、删除等 CRUD 操作。
    所有涉及特定会话的操作都会带 user_id 参数做权限校验，
    防止用户访问他人会话。

    Attributes:
        session_factory: 异步 Session 工厂（与 AuthService 共享同一 auth engine）。
    """

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]):
        """
        初始化 ThreadService。

        Args:
            session_factory: 异步 Session 工厂。
        """
        self.session_factory = session_factory

    async def create_thread(
        self, user_id: str, title: str, thread_id: Optional[str] = None
    ) -> Thread:
        """
        创建会话记录。

        Args:
            user_id: 所属用户 ID。
            title: 会话标题（建议取首条用户消息前若干字符）。
            thread_id: 可选的会话 ID；不传则自动生成 UUID。
                允许外部传入是为了与 LangGraph 已使用的 thread_id 保持一致
                （ChatService 惰性创建场景：流式过程中已生成并使用 thread_id，
                流结束后才落库）。

        Returns:
            Thread: 创建后的会话对象。
        """
        thread = Thread(
            id=thread_id or str(uuid.uuid4()),
            user_id=user_id,
            title=title[:100],  # 防止超长
        )
        async with self.session_factory() as session:
            session.add(thread)
            await session.commit()
            await session.refresh(thread)
        _logger.info("会话创建：thread_id=%s, user_id=%s, title=%s", thread.id, user_id, title[:30])
        return thread

    async def list_threads(self, user_id: str) -> list[Thread]:
        """
        列出指定用户的所有会话，按 updated_at 倒序。

        Args:
            user_id: 用户 ID。

        Returns:
            list[Thread]: 会话列表，最近更新的在前。
        """
        async with self.session_factory() as session:
            result = await session.execute(
                select(Thread)
                .where(Thread.user_id == user_id)
                .order_by(Thread.updated_at.desc())
            )
            return list(result.scalars().all())

    async def get_thread(self, thread_id: str, user_id: str) -> Optional[Thread]:
        """
        获取会话并校验属主。

        任何对单个会话的操作都必须先调用此方法做权限校验，
        防止用户访问他人会话。

        Args:
            thread_id: 会话 ID。
            user_id: 当前用户 ID。

        Returns:
            Optional[Thread]: 存在且归属当前用户则返回，否则 None。
        """
        async with self.session_factory() as session:
            result = await session.execute(
                select(Thread).where(
                    Thread.id == thread_id,
                    Thread.user_id == user_id,
                )
            )
            return result.scalar_one_or_none()

    async def update_thread_title(
        self, thread_id: str, user_id: str, title: str
    ) -> Optional[Thread]:
        """
        更新会话标题。

        Args:
            thread_id: 会话 ID。
            user_id: 当前用户 ID（用于权限校验）。
            title: 新标题。

        Returns:
            Optional[Thread]: 更新后的会话对象，不存在或无权限则 None。
        """
        async with self.session_factory() as session:
            result = await session.execute(
                select(Thread).where(
                    Thread.id == thread_id,
                    Thread.user_id == user_id,
                )
            )
            thread = result.scalar_one_or_none()
            if not thread:
                return None
            thread.title = title[:100]
            await session.commit()
            await session.refresh(thread)
            return thread

    async def touch_thread(self, thread_id: str, user_id: str) -> None:
        """
        更新会话的 updated_at 时间戳，用于列表排序。

        不校验是否存在——若不存在说明 thread 记录尚未创建（流式中），
        后续 create_thread 时会自动写入 created_at/updated_at。

        Args:
            thread_id: 会话 ID。
            user_id: 当前用户 ID（用于权限校验）。
        """
        async with self.session_factory() as session:
            result = await session.execute(
                select(Thread).where(
                    Thread.id == thread_id,
                    Thread.user_id == user_id,
                )
            )
            thread = result.scalar_one_or_none()
            if not thread:
                return
            # 触发 onupdate
            thread.updated_at = datetime.now(timezone.utc)
            await session.commit()

    async def delete_thread(self, thread_id: str, user_id: str) -> bool:
        """
        删除会话记录。

        注意：此方法只删 auth DB 中的元数据记录，
        checkpointer 中的消息状态由调用方（ChatService）负责清理。

        Args:
            thread_id: 会话 ID。
            user_id: 当前用户 ID（用于权限校验）。

        Returns:
            bool: 是否删除成功。
        """
        async with self.session_factory() as session:
            result = await session.execute(
                select(Thread).where(
                    Thread.id == thread_id,
                    Thread.user_id == user_id,
                )
            )
            thread = result.scalar_one_or_none()
            if not thread:
                _logger.warning("会话删除失败：thread_id=%s 不存在或无权访问", thread_id)
                return False
            await session.delete(thread)
            await session.commit()
            _logger.info("会话删除：thread_id=%s, user_id=%s", thread_id, user_id)
            return True
