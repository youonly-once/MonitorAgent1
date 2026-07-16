import asyncio

from langchain_core.tools import StructuredTool
from langchain_mcp_adapters.client import MultiServerMCPClient


def async_to_sync_tool(async_tool):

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

    def __init__(self, client: MultiServerMCPClient):
        self.client = client
        self._tools_cache = None

    def get_tools(self):
        if self._tools_cache is None:
            self._tools_cache = asyncio.run( self.client.get_tools())
        return self._tools_cache

    def refresh_tools(self):
        self._tools_cache =  asyncio.run(self.client.get_tools())



