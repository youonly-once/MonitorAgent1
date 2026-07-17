"""
MCP 容器模块。

负责管理 MultiServerMCPClient 的创建与 MCP 工具列表的全局缓存。
由于 get_tools() 为异步方法，工具列表在应用 lifespan 中初始化后
通过 set_mcp_tools() 写入全局缓存，供后续同步 provider 读取。
"""

from dependency_injector import containers, providers
from langchain_mcp_adapters.client import MultiServerMCPClient

# 缓存已初始化的 tools，避免在事件循环运行时再次调用异步方法
_mcp_tools_cache = None


def create_mcp_client(settings):
    """
    根据配置创建 MultiServerMCPClient 实例。

    Args:
        settings: 应用配置对象，需包含 mcp_servers 字典。

    Returns:
        MultiServerMCPClient: 已配置好的 MCP 多服务客户端。
    """
    return MultiServerMCPClient(
        {
            "weather": {
                "url": settings.mcp_servers["weather"].url,
                "transport": "streamable_http",
                "headers": settings.mcp_servers["weather"].headers
            },
            "test": {
                "url": settings.mcp_servers["test"].url,
                "transport": "streamable_http",
                "headers": settings.mcp_servers["test"].headers
            }
        }
    )


def set_mcp_tools(tools):
    """
    将异步获取到的 MCP 工具列表缓存到全局变量。

    Args:
        tools: 通过 await client.get_tools() 获取到的工具对象列表。
    """
    global _mcp_tools_cache
    _mcp_tools_cache = tools


def create_tools(client: MultiServerMCPClient):
    """
    返回已缓存的 MCP 工具列表。

    注意：本函数不实际调用 client.get_tools()，仅读取 lifespan 阶段
    通过 set_mcp_tools() 写入的缓存。若缓存为空则抛出 RuntimeError。

    Args:
        client: MCP 客户端实例（当前未实际使用，仅满足 provider 签名）。

    Returns:
        list: 缓存的工具对象列表。

    Raises:
        RuntimeError: 当 MCP tools 尚未初始化时抛出。
    """
    global _mcp_tools_cache
    if _mcp_tools_cache is None:
        raise RuntimeError(
            "MCP tools 尚未初始化。请在应用 lifespan 中先调用 await client.get_tools() 并使用 set_mcp_tools() 缓存。"
        )
    return _mcp_tools_cache


class McpContainer(containers.DeclarativeContainer):
    """
    MCP 子容器。

    Attributes:
        settings: 外部注入的配置依赖。
        mcp_client: MultiServerMCPClient 单例。
        mcp_tools: 缓存后的 MCP 工具列表 provider。
    """

    settings = providers.Dependency()
    # MCP Client（单例）
    mcp_client = providers.Singleton(
        create_mcp_client,
        settings=settings
    )

    mcp_tools = providers.Callable(
        create_tools, mcp_client
    )