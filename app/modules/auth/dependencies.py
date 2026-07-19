"""
认证依赖模块。

提供 FastAPI 依赖注入函数，用于接口级别的认证与授权校验。
- get_current_user: 校验 Token 并返回当前用户（已登录即可）
- require_admin: 要求当前用户必须是 admin 角色
"""

from dependency_injector.wiring import inject, Provide
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer

from core.container.app_container import AppContainer
from modules.auth.auth_models import User
from modules.auth.auth_service import AuthService

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


@inject
async def get_current_user(
    token: str = Depends(oauth2_scheme),
    auth_service: AuthService = Depends(Provide[AppContainer.auth_container.auth_service]),
) -> User:
    """
    获取当前登录用户。

    从 Authorization header 中提取 Bearer Token，
    验证有效性后返回对应的用户对象。

    Args:
        token: Bearer Token。
        auth_service: 认证服务实例（DI 注入）。

    Returns:
        User: 当前认证用户。

    Raises:
        HTTPException: 401 - Token 无效或用户不存在。
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="无效的凭证",
        headers={"WWW-Authenticate": "Bearer"},
    )

    user_id = auth_service.decode_token(token, expected_type="access")
    if user_id is None:
        raise credentials_exception

    user = await auth_service.get_user_by_id(user_id)
    if user is None:
        raise credentials_exception
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户已被禁用",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


async def require_admin(
    current_user: User = Depends(get_current_user),
) -> User:
    """
    要求当前用户必须是管理员。

    Args:
        current_user: 当前登录用户（由 get_current_user 注入）。

    Returns:
        User: 当前管理员用户。

    Raises:
        HTTPException: 403 - 非管理员用户。
    """
    if current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="需要管理员权限",
        )
    return current_user
