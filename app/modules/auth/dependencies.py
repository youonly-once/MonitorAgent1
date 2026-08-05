"""
认证依赖模块。

提供 FastAPI 依赖注入函数，用于接口级别的认证与授权校验。
- get_current_user: 校验 Token 并返回当前用户（已登录即可）
- require_admin: 要求当前用户必须是 admin 角色
"""

from dependency_injector.wiring import inject, Provide
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError
from jose.exceptions import ExpiredSignatureError

from app.core.container.app_container import AppContainer
from app.modules.auth.auth_models import User
from app.modules.auth.auth_service import AuthService

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


def _auth_error(code: str, message: str) -> HTTPException:
    """构造统一格式的认证错误响应。"""
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail={"code": code, "message": message},
        headers={"WWW-Authenticate": "Bearer"},
    )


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
        HTTPException: 401 - Token 无效、过期或用户不存在。
    """
    try:
        user_id = auth_service.decode_token(token, expected_type="access")
    except ExpiredSignatureError:
        raise _auth_error("TOKEN_EXPIRED", "访问令牌已过期")
    except JWTError:
        raise _auth_error("TOKEN_INVALID", "无效的凭证")

    user = await auth_service.get_user_by_id(user_id)
    if user is None:
        raise _auth_error("USER_NOT_FOUND", "用户不存在")
    if not user.is_active:
        raise _auth_error("USER_DISABLED", "用户已被禁用")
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
