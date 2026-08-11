"""
工具摘要生成模块。

提供将完整工具 schema 压缩为轻量摘要的工具函数，
用于分组选择阶段减少 token 消耗。

两种摘要模式：
1. name_only: 仅保留工具名称，不保留描述和参数（用于分组级概览）
2. brief: 保留工具名称 + 一句话描述，参数 schema 为空（用于 bind_tools 摘要模式）
"""

import json
import logging
from typing import Any

from langchain_core.tools import BaseTool, StructuredTool

logger = logging.getLogger(__name__)


def make_brief_tool_schema(tool: BaseTool) -> dict[str, Any]:
    """
    将工具的完整 schema 压缩为摘要版：保留 name + 一句话描述，清空参数。

    摘要版 schema 用于分组选择阶段，大幅减少 token 消耗：
    - 完整 schema 约 300-500 token/工具
    - 摘要版约 30-50 token/工具

    Args:
        tool: 原始工具实例。

    Returns:
        dict: 摘要版 function schema，符合 OpenAI function calling 格式。
    """
    description = getattr(tool, "description", "") or ""
    # 只取描述的第一句话
    first_sentence = description.split("。")[0]
    if not first_sentence:
        first_sentence = description.split(".")[0]
    if len(first_sentence) > 100:
        first_sentence = first_sentence[:100] + "..."

    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": first_sentence,
            "parameters": {
                "type": "object",
                "properties": {},
                "required": [],
            },
        },
    }


def make_brief_tool(tool: BaseTool) -> StructuredTool:
    """
    创建摘要版工具实例：保留名称和简短描述，参数 schema 为空。

    摘要版工具仅用于 bind_tools 注入，让 LLM 知道有哪些工具可用。
    当 LLM 选择某个工具时，由于参数 schema 为空，LLM 会生成不带参数的 tool_call，
    后续由 GroupSelectNode/路由逻辑替换为完整版工具。

    注意：摘要版工具的 func/coroutine 指向原工具的实际执行函数，
    确保 ToolExecutorNode 可以正常执行。

    Args:
        tool: 原始工具实例。

    Returns:
        StructuredTool: 摘要版工具实例。
    """
    description = getattr(tool, "description", "") or ""
    first_sentence = description.split("。")[0]
    if not first_sentence:
        first_sentence = description.split(".")[0]
    if len(first_sentence) > 100:
        first_sentence = first_sentence[:100] + "..."

    # 获取原工具的执行函数
    func = getattr(tool, "func", None)
    coroutine = getattr(tool, "coroutine", None)

    return StructuredTool.from_function(
        func=func,
        coroutine=coroutine,
        name=tool.name,
        description=first_sentence,
        # 空 schema：让 LLM 知道工具存在但不暴露完整参数
        args_schema=None,
    )


def make_group_select_tool_schemas(
    tools: list[BaseTool],
) -> list[dict[str, Any]]:
    """
    为一组工具生成摘要版 schema 列表，用于 bind_tools 的 kwargs 格式。

    Args:
        tools: 工具列表。

    Returns:
        list[dict]: 摘要版 schema 列表。
    """
    return [make_brief_tool_schema(t) for t in tools]


def estimate_tool_tokens(tool: BaseTool) -> int:
    """
    估算工具 schema 占用的 token 数（粗略估算：1 中文字 ≈ 1.5 token）。

    Args:
        tool: 工具实例。

    Returns:
        int: 估算的 token 数。
    """
    schema = tool.args_schema
    if schema:
        schema_json = schema.schema_json()
        return int(len(schema_json) * 0.6)
    # 无 schema 时只算 name + description
    text = f"{tool.name} {getattr(tool, 'description', '')}"
    return int(len(text) * 0.6)


def estimate_brief_tool_tokens() -> int:
    """
    估算一个摘要版工具的 token 数。

    Returns:
        int: 估算的 token 数（约 30-50）。
    """
    return 50
