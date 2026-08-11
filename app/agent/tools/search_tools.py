"""
跨组工具搜索工具模块。

提供一个 search_available_tools 工具，允许 LLM 在当前分组之外
搜索其他可用的工具。当 LLM 判断当前分组的工具无法满足用户需求时，
可调用此工具发现并激活其他分组的工具。

此工具始终跟随 LLM bind_tools 注入，不受分组选择限制。
"""

import logging
from typing import TYPE_CHECKING

from langchain_core.tools import StructuredTool

if TYPE_CHECKING:
    from utils.tool_group_manager import ToolGroupManager

logger = logging.getLogger(__name__)


def create_search_tools_tool(group_manager: "ToolGroupManager") -> StructuredTool:
    """
    创建跨组工具搜索工具（闭包绑定 ToolGroupManager）。

    工具功能：根据关键词在所有分组的工具中搜索匹配的工具，
    返回工具名称、简短描述和所属分组。LLM 可据此决定是否切换分组。

    Args:
        group_manager: 工具分组管理器实例。

    Returns:
        StructuredTool: 可被 LLM 绑定调用的搜索工具。
    """

    async def _search_available_tools(keyword: str, limit: int = 10) -> str:
        """
        搜索当前分组之外的可用工具。

        当你判断当前分组的工具无法满足用户需求时，使用此工具搜索其他分组的工具。
        搜索结果会返回工具名称、描述和所属分组。如果你发现更合适的工具，
        请告诉用户需要切换到对应分组，或在回复中说明哪些工具更适合处理此问题。

        Args:
            keyword: 搜索关键词，用于匹配工具名称和描述。
            limit: 返回结果数量上限，默认 10。

        Returns:
            str: 匹配的工具列表，格式为 JSON。
        """
        results = group_manager.search_tools_by_keyword(keyword, limit=limit)

        if not results:
            return f"未找到与 '{keyword}' 相关的工具。"

        # 格式化输出
        formatted = []
        for r in results:
            formatted.append(
                f"- {r['name']} (分组: {r['group']}): {r['description'][:80]}"
            )
        header = f"搜索到 {len(results)} 个与 '{keyword}' 相关的工具：\n"
        return header + "\n".join(formatted)

    def _search_available_tools_sync(keyword: str, limit: int = 10) -> str:
        """
        同步版本（仅供兼容，不应在异步上下文中调用）。

        Args:
            keyword: 搜索关键词。
            limit: 返回结果数量上限。

        Returns:
            str: 匹配的工具列表。
        """
        import asyncio
        loop = asyncio.get_event_loop()
        if loop.is_running():
            raise RuntimeError(
                "不能在异步事件循环中调用同步版本，"
                "请使用 ainvoke() 或确保使用异步执行路径"
            )
        return loop.run_until_complete(_search_available_tools(keyword, limit))

    return StructuredTool.from_function(
        func=_search_available_tools_sync,
        coroutine=_search_available_tools,
        name="search_available_tools",
        description=(
            "搜索当前分组之外的可用工具。当你判断当前分组的工具无法满足用户需求时，"
            "使用此工具按关键词搜索其他分组的工具，返回工具名称、描述和所属分组。"
            "发现更合适的工具后，你可以直接调用它们（系统会自动激活对应分组）。"
        ),
    )
