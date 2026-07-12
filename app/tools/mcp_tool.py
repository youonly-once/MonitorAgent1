import asyncio
from langchain_mcp_adapters.client import MultiServerMCPClient


async def get_weather_mcp()->list:
    mcp_client = MultiServerMCPClient(
        {
            "weather": {

                "url": "https://dashscope.aliyuncs.com/api/v1/mcps/market-cmapi00074002/mcp",
                "transport": "streamable_http",
                "headers": {
                    "Authorization": "Bearer sk-98220bde55ee41b091cbe5ee20db520c"
                }
            }
        })
    tools = await mcp_client.get_tools()
    return tools




