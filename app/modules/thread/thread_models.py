"""
会话 ORM 模型模块。

注意：Thread 模型实际定义在 modules.auth.auth_models 中，
与 User 共享同一个 AuthBase（同库同 metadata）。
此处仅做转义导出，保持模块结构清晰。

为什么不在这里独立定义 AuthBase：
- Thread 表与 User 表在同一个物理数据库（auth DB）中
- 若各定义各的 AuthBase，会导致两套独立的 metadata，
  create_all / migrate 时无法统一管理，且可能引发
  mapper 注册、外键解析等隐性问题
"""

from app.modules.auth.auth_models import Thread

__all__ = ["Thread"]
