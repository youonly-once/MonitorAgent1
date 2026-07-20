"""
通用工具模块。

提供大模型自身无法直接获取或不够可靠的基础能力，
如获取当前时间、安全数学计算、UUID 生成、哈希、编解码等。
"""

import ast
import base64
import hashlib
import operator
import uuid
from datetime import datetime
from urllib.parse import quote, unquote

from langchain.tools import tool


# 安全数学表达式求值允许使用的 AST 节点类型
_ALLOWED_MATH_NODES = (
    ast.Expression,
    ast.BinOp,
    ast.UnaryOp,
    ast.Constant,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.Pow,
    ast.Mod,
    ast.FloorDiv,
    ast.USub,
    ast.UAdd,
)

# AST 运算符到 Python 运算符的映射
_MATH_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.Mod: operator.mod,
    ast.FloorDiv: operator.floordiv,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


def _validate_math_ast(node: ast.AST) -> None:
    """
    校验 AST 仅包含允许的数学运算节点。

    Args:
        node: AST 节点。

    Raises:
        ValueError: 当存在不允许的节点类型时抛出。
    """
    if not isinstance(node, _ALLOWED_MATH_NODES):
        raise ValueError(f"不支持的表达式节点: {type(node).__name__}")
    for child in ast.iter_child_nodes(node):
        _validate_math_ast(child)


def _safe_eval_math(node: ast.AST):
    """
    递归求值仅包含数学运算的 AST 节点。

    Args:
        node: AST 节点。

    Returns:
        float | int: 节点求值结果。

    Raises:
        ValueError: 当节点类型不在白名单中时抛出。
        ZeroDivisionError: 当发生除零时抛出。
        TypeError: 当操作数类型不合法时抛出。
    """
    if isinstance(node, ast.Expression):
        return _safe_eval_math(node.body)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float)):
            return node.value
        raise ValueError(f"不支持的常量类型: {type(node.value).__name__}")
    if isinstance(node, ast.BinOp):
        left = _safe_eval_math(node.left)
        right = _safe_eval_math(node.right)
        op_type = type(node.op)
        if op_type not in _MATH_OPERATORS:
            raise ValueError(f"不支持的二元运算符: {op_type.__name__}")
        return _MATH_OPERATORS[op_type](left, right)
    if isinstance(node, ast.UnaryOp):
        operand = _safe_eval_math(node.operand)
        op_type = type(node.op)
        if op_type not in _MATH_OPERATORS:
            raise ValueError(f"不支持的一元运算符: {op_type.__name__}")
        return _MATH_OPERATORS[op_type](operand)
    raise ValueError(f"不支持的表达式节点: {type(node).__name__}")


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
def calculate_expression(expression: str) -> str:
    """
    安全地计算数学表达式。

    仅支持加、减、乘、除、整除、取模、幂运算以及一元正负号。
    不支持变量、函数调用等任意代码执行。

    Args:
        expression: 数学表达式字符串，例如 "(1 + 2) * 3 / 4"。

    Returns:
        str: 计算结果的字符串表示。失败时返回错误信息。
    """
    if not expression or not expression.strip():
        return "表达式不能为空"
    try:
        tree = ast.parse(expression.strip(), mode="eval")
        _validate_math_ast(tree)
        result = _safe_eval_math(tree)
        return str(result)
    except ZeroDivisionError:
        return "错误：除零"
    except Exception as e:
        return f"计算失败：{e}"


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
        calculate_expression,
        generate_uuid,
        hash_text,
        encode_base64,
        decode_base64,
        url_encode,
        url_decode,
    ]
