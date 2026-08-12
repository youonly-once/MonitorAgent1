"""
MCP 服务认证工具模块。

提供 AES ECB 加密、登录接口调用以及 token 获取功能，
用于在 MCP 客户端初始化前动态获取认证 token。
"""

import base64
import logging

import httpx
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad

_logger = logging.getLogger(__name__)


def aes_ecb_encrypt(plaintext: str, key: str) -> str:
    """
    使用 AES-ECB-PKCS5 模式加密明文。

    与 Java 端 AESCrypt.encryptECB 逻辑对齐。

    Args:
        plaintext: 待加密的明文字符串。
        key: AES 密钥字符串（16 字节对应 AES-128）。

    Returns:
        str: 加密后的 Base64 编码字符串。
    """
    key_bytes = key.encode("utf-8")
    plaintext_bytes = plaintext.encode("utf-8")
    cipher = AES.new(key_bytes, AES.MODE_ECB)
    padded = pad(plaintext_bytes, AES.block_size)
    ciphertext = cipher.encrypt(padded)
    return base64.b64encode(ciphertext).decode("utf-8")


async def login_and_get_token(
    login_url: str,
    username: str,
    password: str,
    aes_key: str,
    token_header: str,
    verify: bool = True,
) -> str:
    """
    调用登录接口并返回 token。

    密码会先经过 AES ECB 加密后再发送。

    Args:
        login_url: 登录接口 URL。
        username: 登录用户名。
        password: 登录密码（明文）。
        aes_key: AES 加密密钥。
        token_header: token 在返回结果中的字段名（如 "sx-jwt"）。
        verify: 是否校验 SSL 证书，默认 True。
            当登录接口使用自签名证书时，可设为 False 跳过校验。

    Returns:
        str: 登录成功返回的 JWT token。

    Raises:
        RuntimeError: 登录失败时抛出，包含错误信息。
    """
    encrypted_pwd = aes_ecb_encrypt(password, aes_key)

    payload = {
        "userName": username,
        "pwd": encrypted_pwd,
    }

    _logger.info("正在调用登录接口获取 token: %s", login_url)

    async with httpx.AsyncClient(timeout=30.0, verify=verify) as client:
        response = await client.post(login_url, json=payload)
        response.raise_for_status()
        data = response.json()

    if data.get("ok") is False:
        msg = data.get("msg", "未知错误")
        raise RuntimeError(f"MCP 登录失败：{msg}")

    token = data.get(token_header)
    if not token:
        raise RuntimeError(
            f"登录响应中未找到 token 字段 '{token_header}'，响应：{data}"
        )

    _logger.info("MCP 登录成功，获取到 token: %s...", token[:20])
    return token
