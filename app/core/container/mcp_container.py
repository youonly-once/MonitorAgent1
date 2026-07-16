from dependency_injector import containers, providers
from langchain_mcp_adapters.client import MultiServerMCPClient
from config.settings import settings
from tools.mcp_tool import MCPToolManager
from config.settings import Settings
from core.container.config_container import ConfigContainer
class McpContainer(containers.DeclarativeContainer):

    # MCP Client（单例）
    mcp_client = providers.Singleton(
        MultiServerMCPClient,
        {
            "weather": {
                "url": settings.mcp_servers["weather"].url,
                "transport": "streamable_http",
                "headers": settings.mcp_servers["weather"].headers
            },
            "test": {
                "url": settings.mcp_servers["weather"].url,
                "transport": "streamable_http",
                "headers": settings.mcp_servers["weather"].headers
            }
        }
    )

    # ToolManager（单例）
    tool_manager = providers.Singleton(
        MCPToolManager,
        client=mcp_client
    )