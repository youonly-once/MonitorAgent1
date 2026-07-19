"""
用户库 ORM 模型模块。

所有用户相关的 SQLAlchemy 模型继承自独立的 AuthBase，
与 checkpointer 数据库完全隔离，避免 metadata 交叉污染。
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class AuthBase(DeclarativeBase):
    """
    用户库的基类。

    独立于其他数据库的 Base，确保 metadata 互不干扰。
    """
    pass


class User(AuthBase):
    """
    用户表模型。

    Attributes:
        id: 用户唯一标识（UUID 字符串）。
        username: 用户名，唯一且建索引。
        hashed_password: bcrypt 哈希后的密码。
        role: 角色，admin / user。
        is_active: 是否启用。
        created_at: 创建时间。
    """

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    hashed_password: Mapped[str] = mapped_column(String(128))
    role: Mapped[str] = mapped_column(String(16), default="user")
    is_active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Thread(AuthBase):
    """
    会话表模型。

    作为用户的会话目录索引，只存元数据（标题、归属、时间），
    不存消息内容——消息由 checkpointer 持久化。
    这样 auth DB 与 checkpointer DB 职责清晰分离，
    切换 checkpointer 类型不影响会话列表查询。

    Attributes:
        id: 会话唯一标识（UUID），同时作为 LangGraph 的 thread_id。
        user_id: 所属用户 ID，外键指向 users.id。
        title: 会话标题（取首条用户消息前若干字符）。
        created_at: 创建时间。
        updated_at: 最后更新时间，用于列表排序。
    """

    __tablename__ = "threads"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id"), index=True, nullable=False
    )
    title: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )
