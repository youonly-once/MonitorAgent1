"""
认证相关 API 路由模块。

提供登录、Token 刷新、获取当前用户、创建用户（管理员）等接口。
"""

import logging

from dependency_injector.wiring import inject, Provide
from fastapi import APIRouter, Depends, HTTPException, status
from jose import JWTError
from jose.exceptions import ExpiredSignatureError

from app.core.container.app_container import AppContainer
from app.modules.auth.auth_models import User
from app.modules.auth.auth_service import AuthService
from app.modules.auth.dependencies import get_current_user, require_admin, _auth_error
from app.modules.auth.schemas import (
    CreateUserRequest,
    LoginRequest,
    RefreshRequest,
    TokenResponse,
    UserResponse,
)

router = APIRouter(
    prefix="/auth",
    tags=["Auth"],
)

logger = logging.getLogger(__name__)


@router.post("/login", response_model=TokenResponse)
@inject
async def login(
    body: LoginRequest,
    auth_service: AuthService = Depends(Provide[AppContainer.auth_container.auth_service]),
):
    """
    用户登录。

    使用用户名和密码登录，返回 access_token 和 refresh_token。

    Args:
        body: 登录请求体，包含 username 和 password。
        auth_service: 认证服务实例（DI 注入）。

    Returns:
        TokenResponse: 包含 access_token、refresh_token、token_type、expires_in。
    """
    logger.info("用户登录请求: username=%s", body.username)
    user = await auth_service.authenticate_user(body.username, body.password)
    if not user:
        logger.warning("登录失败: username=%s, 原因=密码错误", body.username)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户名或密码错误",
            headers={"WWW-Authenticate": "Bearer"},
        )

    access_token = auth_service.create_access_token(user.id)
    refresh_token = auth_service.create_refresh_token(user.id)
    logger.info("用户登录成功: username=%s, role=%s", user.username, user.role)
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        token_type="bearer",
        expires_in=auth_service.access_token_expire_minutes * 60,
    )


@router.post("/refresh", response_model=TokenResponse)
@inject
async def refresh_token(
    body: RefreshRequest,
    auth_service: AuthService = Depends(Provide[AppContainer.auth_container.auth_service]),
):
    """
    刷新 Access Token。

    使用 refresh_token 换取新的 access_token 和 refresh_token。

    Args:
        body: 刷新请求体，包含 refresh_token。
        auth_service: 认证服务实例（DI 注入）。

    Returns:
        TokenResponse: 新的 access_token 和 refresh_token。
    """
    try:
        user_id = auth_service.decode_token(body.refresh_token, expected_type="refresh")
    except ExpiredSignatureError:
        logger.warning("Token 刷新失败: refresh_token 已过期")
        raise _auth_error("REFRESH_TOKEN_EXPIRED", "刷新令牌已过期")
    except JWTError as e:
        logger.warning("Token 刷新失败: refresh_token 无效, error=%s", str(e))
        raise _auth_error("REFRESH_TOKEN_INVALID", "刷新令牌无效")

    user = await auth_service.get_user_by_id(user_id)
    if user is None:
        logger.warning("Token 刷新失败: 用户不存在 user_id=%s", user_id)
        raise _auth_error("USER_NOT_FOUND", "用户不存在")
    if not user.is_active:
        logger.warning("Token 刷新失败: 用户已禁用 user_id=%s", user_id)
        raise _auth_error("USER_DISABLED", "用户已被禁用")

    logger.info("Token 刷新成功: user_id=%s", user_id)
    access_token = auth_service.create_access_token(user.id)
    new_refresh_token = auth_service.create_refresh_token(user.id)
    return TokenResponse(
        access_token=access_token,
        refresh_token=new_refresh_token,
        token_type="bearer",
        expires_in=auth_service.access_token_expire_minutes * 60,
    )


@router.get("/me", response_model=UserResponse)
async def get_me(current_user: User = Depends(get_current_user)):
    """
    获取当前登录用户信息。

    Args:
        current_user: 当前登录用户（由依赖注入）。

    Returns:
        UserResponse: 当前用户信息。
    """
    return _user_to_response(current_user)


@router.post("/logout")
async def logout(current_user: User = Depends(get_current_user)):
    """
    用户登出。

    JWT 无状态，服务端不存储 token，因此登出操作主要是
    通知前端清除本地 token。接口需要鉴权以确认登出用户身份，
    便于后续扩展（如加入黑名单、记录审计日志等）。

    Args:
        current_user: 当前登录用户（由依赖注入）。

    Returns:
        dict: 登出成功消息。
    """
    logger.info("用户登出: username=%s, role=%s", current_user.username, current_user.role)
    return {"message": "已登出", "user_id": current_user.id}


@router.post("/users", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
@inject
async def create_user(
    body: CreateUserRequest,
    _admin: User = Depends(require_admin),
    auth_service: AuthService = Depends(Provide[AppContainer.auth_container.auth_service]),
):
    """
    创建新用户（管理员操作）。

    Args:
        body: 创建用户请求体。
        _admin: 当前管理员用户（权限校验）。
        auth_service: 认证服务实例（DI 注入）。

    Returns:
        UserResponse: 新创建的用户信息。
    """
    logger.info("管理员 %s 创建用户: username=%s, role=%s", _admin.username, body.username, body.role)
    try:
        user = await auth_service.create_user(
            username=body.username,
            password=body.password,
            role=body.role,
        )
    except ValueError as e:
        logger.warning("创建用户失败: username=%s, error=%s", body.username, str(e))
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    return _user_to_response(user)


@router.get("/users", response_model=list[UserResponse])
@inject
async def list_users(
    _admin: User = Depends(require_admin),
    auth_service: AuthService = Depends(Provide[AppContainer.auth_container.auth_service]),
):
    """
    获取所有用户列表（管理员操作）。

    Args:
        _admin: 当前管理员用户（权限校验）。
        auth_service: 认证服务实例（DI 注入）。

    Returns:
        list[UserResponse]: 用户列表。
    """
    users = await auth_service.list_users()
    logger.info("管理员 %s 获取用户列表: count=%d", _admin.username, len(users))
    return [_user_to_response(u) for u in users]


def _user_to_response(user: User) -> UserResponse:
    """
    将 User ORM 对象转换为 UserResponse Schema。

    Args:
        user: User ORM 对象。

    Returns:
        UserResponse: 用户响应模型。
    """
    return UserResponse(
        id=user.id,
        username=user.username,
        role=user.role,
        is_active=user.is_active,
        created_at=user.created_at.isoformat() if user.created_at else "",
    )
