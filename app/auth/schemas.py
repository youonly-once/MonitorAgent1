"""
用户认证相关 Pydantic Schema。

定义登录、注册、Token 响应、用户信息等请求/响应的数据模型。
"""

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    """
    登录请求体。

    Attributes:
        username: 用户名。
        password: 密码明文。
    """
    username: str = Field(..., min_length=1, max_length=64, description="用户名")
    password: str = Field(..., min_length=1, description="密码")


class TokenResponse(BaseModel):
    """
    Token 响应。

    Attributes:
        access_token: 访问令牌。
        refresh_token: 刷新令牌。
        token_type: 令牌类型，固定为 "bearer"。
        expires_in: access_token 有效期（秒）。
    """
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class UserResponse(BaseModel):
    """
    用户信息响应。

    Attributes:
        id: 用户 ID。
        username: 用户名。
        role: 角色。
        is_active: 是否启用。
        created_at: 创建时间（ISO 格式字符串）。
    """
    id: str
    username: str
    role: str
    is_active: bool
    created_at: str


class CreateUserRequest(BaseModel):
    """
    创建用户请求体（管理员操作）。

    Attributes:
        username: 用户名。
        password: 密码明文。
        role: 角色，默认为 user。
    """
    username: str = Field(..., min_length=1, max_length=64, description="用户名")
    password: str = Field(..., min_length=6, max_length=128, description="密码（至少6位）")
    role: str = Field(default="user", pattern="^(admin|user)$", description="角色：admin 或 user")


class RefreshRequest(BaseModel):
    """
    刷新 Token 请求体。

    Attributes:
        refresh_token: 刷新令牌。
    """
    refresh_token: str
