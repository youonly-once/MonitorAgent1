from dependency_injector import containers, providers
from langchain_mcp_adapters.client import MultiServerMCPClient

# 缓存已初始化的 tools，避免在事件循环运行时再次调用异步方法
_mcp_tools_cache = None


def create_mcp_client(settings):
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
    global _mcp_tools_cache
    _mcp_tools_cache = tools


def create_tools(client: MultiServerMCPClient):
    global _mcp_tools_cache
    if _mcp_tools_cache is None:
        raise RuntimeError(
            "MCP tools 尚未初始化。请在应用 lifespan 中先调用 await client.get_tools() 并使用 set_mcp_tools() 缓存。"
        )
    return _mcp_tools_cache


class McpContainer(containers.DeclarativeContainer):

    settings = providers.Dependency()
    # MCP Client（单例）
    mcp_client = providers.Singleton(
        create_mcp_client,
        settings=settings
    )

    mcp_tools = providers.Callable(
        create_tools, mcp_client
    )