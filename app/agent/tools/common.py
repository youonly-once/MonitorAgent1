"""
通用工具模块。

提供大模型自身无法直接获取或不够可靠的基础能力，
如获取当前时间、安全数学计算、UUID 生成、哈希、编解码等。
"""

import base64
import hashlib
import uuid
from datetime import datetime
from urllib.parse import quote, unquote

from langchain.tools import tool


@tool
def get_current_datetime(timezone: str = "Asia/Shanghai", time_format: str = "%Y-%m-%d %H:%M:%S") -> str:
    """
    获取当前日期和时间。

    部分大模型无法感知实时时间，本工具可提供指定时区下的当前时间。

    Args:
        timezone: 目标时区，例如 "Asia/Shanghai"、"UTC"、"America/New_York"。
            使用 IANA 时区名称，默认北京/上海时间。
        time_format: 输出格式，遵循 datetime.strftime 格式字符串，默认 "%Y-%m-%d %H:%M:%S"。

    Returns:
        str: 格式化后的当前时间字符串。
    """
    from zoneinfo import ZoneInfo, available_timezones

    tz_name = timezone or "Asia/Shanghai"
    if tz_name not in available_timezones():
        tz_name = "Asia/Shanghai"
    now = datetime.now(ZoneInfo(tz_name))
    return now.strftime(time_format or "%Y-%m-%d %H:%M:%S")



@tool
def generate_uuid(version: int = 4) -> str:
    """
    生成 UUID 字符串。

    Args:
        version: UUID 版本，当前仅支持 4（随机 UUID），默认 4。

    Returns:
        str: UUID 字符串。
    """
    if version == 4:
        return str(uuid.uuid4())
    return str(uuid.uuid4())


@tool
def hash_text(text: str, algorithm: str = "sha256") -> str:
    """
    计算文本哈希值。

    Args:
        text: 待哈希的原始文本。
        algorithm: 哈希算法，支持 md5、sha1、sha256、sha512，默认 sha256。

    Returns:
        str: 十六进制哈希字符串。
    """
    algo = (algorithm or "sha256").lower()
    if algo not in {"md5", "sha1", "sha256", "sha512"}:
        algo = "sha256"
    hasher = hashlib.new(algo)
    hasher.update(text.encode("utf-8"))
    return hasher.hexdigest()


@tool
def encode_base64(text: str) -> str:
    """
    将文本编码为 Base64。

    Args:
        text: 待编码的原始文本。

    Returns:
        str: Base64 编码后的字符串。
    """
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


@tool
def decode_base64(encoded_text: str) -> str:
    """
    将 Base64 字符串解码为文本。

    Args:
        encoded_text: Base64 编码字符串。

    Returns:
        str: 解码后的原始文本。失败时返回错误信息。
    """
    try:
        return base64.b64decode(encoded_text).decode("utf-8")
    except Exception as e:
        return f"Base64 解码失败：{e}"


@tool
def url_encode(text: str) -> str:
    """
    对文本进行 URL 编码。

    Args:
        text: 待编码的原始文本。

    Returns:
        str: URL 编码后的字符串。
    """
    return quote(text, safe="")


@tool
def url_decode(encoded_text: str) -> str:
    """
    对 URL 编码字符串进行解码。

    Args:
        encoded_text: URL 编码字符串。

    Returns:
        str: 解码后的原始文本。失败时返回错误信息。
    """
    try:
        return unquote(encoded_text)
    except Exception as e:
        return f"URL 解码失败：{e}"


def get_common_tools():
    """
    获取所有通用本地工具列表。

    Returns:
        list: 通用工具对象列表，可用于绑定到 LangChain LLM。
    """
    return [
        get_current_datetime,
        generate_uuid,
        hash_text,
        encode_base64,
        decode_base64,
        url_encode,
        url_decode,
    ]
