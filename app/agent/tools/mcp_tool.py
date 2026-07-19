"""
MCP 工具同步适配模块。

提供将异步 MCP 工具包装为同步 LangChain StructuredTool 的能力，
以便在同步上下文中使用。
"""

import asyncio

from langchain_core.tools import StructuredTool
from langchain_mcp_adapters.client import MultiServerMCPClient


def async_to_sync_tool(async_tool):
    """
    将异步工具包装为可在同步代码中调用的 StructuredTool。

    内部使用 asyncio.run 执行 async_tool.ainvoke，适用于
    非异步上下文（如某些同步节点或测试场景）。

    Args:
        async_tool: 原始的异步工具实例（含 ainvoke 方法）。

    Returns:
        StructuredTool: 包装后的同步工具实例，保留原始名称、描述和参数 schema。
    """

    def sync_func(**kwargs):
        return asyncio.run(
            async_tool.ainvoke(kwargs)
        )

    return StructuredTool.from_function(
        func=sync_func,
        name=async_tool.name,
        description=async_tool.description,
        args_schema=async_tool.args_schema
    )

class MCPToolManager:
    """
    MCP 工具管理器。

    封装 MCP 客户端与工具缓存的交互，支持手动刷新工具列表。

    Attributes:
        client: MultiServerMCPClient 实例。
        _tools_cache: 本地缓存的工具列表。
    """

    def __init__(self, client: MultiServerMCPClient):
        """
        初始化 MCPToolManager。

        Args:
            client: 已配置的 MultiServerMCPClient 实例。
        """
        self.client = client
        self._tools_cache = None

    def get_tools(self):
        """
        获取 MCP 工具列表（带缓存）。

        首次调用时会通过 asyncio.run 同步获取并缓存，后续直接返回缓存值。

        Returns:
            list: MCP 工具对象列表。
        """
        if self._tools_cache is None:
            self._tools_cache = asyncio.run( self.client.get_tools())
        return self._tools_cache

    def refresh_tools(self):
        """
        强制刷新 MCP 工具缓存。

        重新异步获取工具列表并覆盖本地缓存。

        Returns:
            list: 刷新后的 MCP 工具对象列表。
        """
        self._tools_cache =  asyncio.run(self.client.get_tools())



