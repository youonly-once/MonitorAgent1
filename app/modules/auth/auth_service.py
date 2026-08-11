"""
认证服务模块。

封装用户认证相关的核心业务逻辑，包括：
- 密码哈希与校验（bcrypt）
- JWT Token 签发与验证（access_token + refresh_token）
- 用户 CRUD 操作
- 初始管理员账号初始化

会话（Thread）管理已抽离到 modules/thread/thread_service.py。
"""

import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

import bcrypt as _bcrypt
from jose import JWTError, jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.modules.auth.auth_models import User

_logger = logging.getLogger(__name__)


class AuthService:
    """
    认证服务类。

    提供用户认证、Token 管理、用户 CRUD 等核心功能。

    Attributes:
        session_factory: 异步 Session 工厂。
        pwd_context: passlib 密码上下文（bcrypt）。
        secret_key: JWT 签名密钥。
        algorithm: JWT 签名算法。
        access_token_expire_minutes: access_token 有效期（分钟）。
        refresh_token_expire_days: refresh_token 有效期（天）。
    """

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        secret_key: str,
        algorithm: str = "HS256",
        access_token_expire_minutes: int = 120,
        refresh_token_expire_days: int = 7,
    ):
        """
        初始化 AuthService。

        Args:
            session_factory: 异步 Session 工厂。
            secret_key: JWT 签名密钥。
            algorithm: JWT 签名算法。
            access_token_expire_minutes: access_token 有效期（分钟）。
            refresh_token_expire_days: refresh_token 有效期（天）。
        """
        self.session_factory = session_factory
        self.secret_key = secret_key
        self.algorithm = algorithm
        self.access_token_expire_minutes = access_token_expire_minutes
        self.refresh_token_expire_days = refresh_token_expire_days

    # ── 密码相关 ──────────────────────────────────────────────

    # bcrypt 算法硬限制：密码字节长度不能超过 72
    # 超出会抛 ValueError，需要在哈希和校验时统一截断
    _BCRYPT_MAX_BYTES = 72

    def _normalize_password(self, password: str) -> bytes:
        """
        预处理密码：编码为 UTF-8 字节并截断到 bcrypt 允许的最大长度。

        为什么要截断：
        bcrypt 算法设计上只处理前 72 字节，超出部分会被直接丢弃。
        bcrypt 4.x 会对此抛 ValueError，而不是静默截断。
        我们显式截断，保证 hash 和 verify 使用一致的输入，避免行为不一致。

        Args:
            password: 明文密码字符串。

        Returns:
            bytes: 编码后且截断到 72 字节内的密码字节串。
        """
        return password.encode("utf-8")[: self._BCRYPT_MAX_BYTES]

    def hash_password(self, password: str) -> str:
        """
        使用 bcrypt 哈希密码。

        Args:
            password: 明文密码。

        Returns:
            str: 哈希后的密码字符串。
        """
        salt = _bcrypt.gensalt()
        return _bcrypt.hashpw(self._normalize_password(password), salt).decode("utf-8")

    def verify_password(self, plain_password: str, hashed_password: str) -> bool:
        """
        校验密码是否匹配。

        Args:
            plain_password: 明文密码。
            hashed_password: 哈希后的密码。

        Returns:
            bool: 是否匹配。
        """
        return _bcrypt.checkpw(
            self._normalize_password(plain_password),
            hashed_password.encode("utf-8"),
        )

    # ── Token 相关 ────────────────────────────────────────────

    def _create_token(self, subject: str, token_type: str, expires_delta: timedelta) -> str:
        """
        创建 JWT Token。

        Args:
            subject: Token 主题（用户 ID）。
            token_type: Token 类型（access / refresh）。
            expires_delta: 过期时间增量。

        Returns:
            str: 编码后的 JWT 字符串。
        """
        expire = datetime.now(timezone.utc) + expires_delta
        to_encode = {
            "sub": subject,
            "type": token_type,
            "exp": expire,
        }
        return jwt.encode(to_encode, self.secret_key, algorithm=self.algorithm)

    def create_access_token(self, user_id: str) -> str:
        """
        创建 access_token。

        Args:
            user_id: 用户 ID。

        Returns:
            str: access_token。
        """
        return self._create_token(
            subject=user_id,
            token_type="access",
            expires_delta=timedelta(minutes=self.access_token_expire_minutes),
        )

    def create_refresh_token(self, user_id: str) -> str:
        """
        创建 refresh_token。

        Args:
            user_id: 用户 ID。

        Returns:
            str: refresh_token。
        """
        return self._create_token(
            subject=user_id,
            token_type="refresh",
            expires_delta=timedelta(days=self.refresh_token_expire_days),
        )

    def decode_token(self, token: str, expected_type: Optional[str] = None) -> str:
        """
        解码 JWT Token，返回用户 ID。

        Args:
            token: JWT 字符串。
            expected_type: 期望的 Token 类型（access / refresh），None 则不校验。

        Returns:
            str: 用户 ID。

        Raises:
            ExpiredSignatureError: Token 已过期。
            JWTError: Token 无效、格式错误、类型不匹配或缺少 subject。
        """
        try:
            payload = jwt.decode(token, self.secret_key, algorithms=[self.algorithm])
        except Exception:
            _logger.warning("Token 解码失败：token_type=%s", expected_type)
            raise
        user_id: str = payload.get("sub")
        token_type = payload.get("type")
        if user_id is None:
            _logger.warning("Token 解码失败：缺少 subject")
            raise JWTError("Token 缺少 subject")
        if expected_type is not None and token_type != expected_type:
            _logger.warning("Token 类型不匹配：expected=%s, actual=%s", expected_type, token_type)
            raise JWTError(f"Token 类型不匹配，期望 {expected_type}")
        return user_id

    # ── 用户 CRUD ─────────────────────────────────────────────

    async def get_user_by_id(self, user_id: str) -> Optional[User]:
        """
        根据 ID 获取用户。

        Args:
            user_id: 用户 ID。

        Returns:
            Optional[User]: 用户对象，不存在则返回 None。
        """
        async with self.session_factory() as session:
            result = await session.execute(select(User).where(User.id == user_id))
            return result.scalar_one_or_none()

    async def get_user_by_username(self, username: str) -> Optional[User]:
        """
        根据用户名获取用户。

        Args:
            username: 用户名。

        Returns:
            Optional[User]: 用户对象，不存在则返回 None。
        """
        async with self.session_factory() as session:
            result = await session.execute(select(User).where(User.username == username))
            return result.scalar_one_or_none()

    async def create_user(self, username: str, password: str, role: str = "user") -> User:
        """
        创建新用户。

        Args:
            username: 用户名。
            password: 明文密码。
            role: 角色，默认为 user。

        Returns:
            User: 创建后的用户对象。

        Raises:
            ValueError: 用户名已存在。
        """
        existing = await self.get_user_by_username(username)
        if existing:
            _logger.warning("创建用户失败：用户名已存在 username=%s", username)
            raise ValueError(f"用户名已存在：{username}")

        user = User(
            id=str(uuid.uuid4()),
            username=username,
            hashed_password=self.hash_password(password),
            role=role,
            is_active=True,
        )
        async with self.session_factory() as session:
            session.add(user)
            await session.commit()
            await session.refresh(user)
        _logger.info("用户创建：username=%s, role=%s, user_id=%s", username, role, user.id)
        return user

    async def authenticate_user(self, username: str, password: str) -> Optional[User]:
        """
        认证用户（用户名 + 密码）。

        Args:
            username: 用户名。
            password: 明文密码。

        Returns:
            Optional[User]: 认证成功返回用户对象，失败返回 None。
        """
        user = await self.get_user_by_username(username)
        if not user:
            _logger.warning("用户认证失败：用户名不存在 username=%s", username)
            return None
        if not self.verify_password(password, user.hashed_password):
            _logger.warning("用户认证失败：密码错误 username=%s", username)
            return None
        if not user.is_active:
            _logger.warning("用户认证失败：账号已禁用 username=%s", username)
            return None
        _logger.info("用户认证成功：username=%s, role=%s, user_id=%s", username, user.role, user.id)
        return user

    async def list_users(self) -> list[User]:
        """
        获取所有用户列表。

        Returns:
            list[User]: 用户列表。
        """
        async with self.session_factory() as session:
            result = await session.execute(select(User).order_by(User.created_at.desc()))
            return list(result.scalars().all())

    # ── 初始化 ────────────────────────────────────────────────

    async def init_admin_if_needed(self, admin_username: str, admin_password: str) -> None:
        """
        若数据库中不存在指定账号，则创建管理员账号。

        Args:
            admin_username: 管理员用户名。
            admin_password: 管理员密码。
        """
        async with self.session_factory() as session:
            result = await session.execute(select(User).where(User.username == admin_username))
            existing = result.scalar_one_or_none()
            if existing:
                _logger.info("管理员初始化：账号已存在 username=%s", admin_username)
                return

        await self.create_user(
            username=admin_username,
            password=admin_password,
            role="admin",
        )
        _logger.info("管理员初始化：创建成功 username=%s", admin_username)
