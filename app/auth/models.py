"""
用户库 ORM 模型模块。

所有用户相关的 SQLAlchemy 模型继承自独立的 AuthBase，
与 checkpointer 数据库完全隔离，避免 metadata 交叉污染。
"""

from datetime import datetime

from sqlalchemy import DateTime, String, func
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
