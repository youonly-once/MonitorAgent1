import asyncio

from langchain_core.tools import StructuredTool
from langchain_mcp_adapters.client import MultiServerMCPClient


async def get_monitor_mcp()->list:
    # mcp_client = MultiServerMCPClient(
    #     {
    #         "weather": {
    #
    #             "url": "https://dashscope.aliyuncs.com/api/v1/mcps/market-cmapi00074002/mcp",
    #             "transport": "streamable_http",
    #             "headers": {
    #                 "Authorization": "Bearer sk-98220bde55ee41b091cbe5ee20db520c"
    #             }
    #         }
    #     })
    mcp_client = MultiServerMCPClient(
        {
            "weather": {

                "url": "http://127.0.0.1:8095/mcp",
                "transport": "streamable_http",
                "headers": {
                    "sx-jwt": "eyJhbGciOiJIUzI1NiJ9.eyJpYXQiOjE3ODM5NTE3MDYsInN1YiI6IntcImlzdXVlZEF0XCI6MTc4Mzk1MTcwNjY3NCxcIm5pY2tOYW1lXCI6XCLoiJLmlrDog5xcIixcInVzZXJOYW1lXCI6XCJzaHV4aW5zaGVuZ1wiLFwidXNlcklkXCI6XCIxOTIyODQyOTI1MzQwMDI0ODMyXCIsXCJvcmdJZFwiOlwiMVwiLFwiX194X19cIjpcInJOU0N0OGZ0ZUlFU3BSdVoyRExHL1E9PVwifSIsImV4cCI6MTc4Mzk3NzYyNn0.dwOShoTrKh5eQXDVKeFGzt8W6chn7Rohozd8X3ej3Ek"
                }
            }
        })
    tools = await mcp_client.get_tools()
    sync_tools = [
        async_to_sync_tool(tool)
        for tool in tools
    ]

    return sync_tools

#测试异步类型工具
async def get_test_async_mcp()->list:
    # mcp_client = MultiServerMCPClient(
    #     {
    #         "weather": {
    #
    #             "url": "https://dashscope.aliyuncs.com/api/v1/mcps/market-cmapi00074002/mcp",
    #             "transport": "streamable_http",
    #             "headers": {
    #                 "Authorization": "Bearer sk-98220bde55ee41b091cbe5ee20db520c"
    #             }
    #         }
    #     })
    mcp_client = MultiServerMCPClient(
        {
            "weather": {

                "url": "http://127.0.0.1:8095/mcp/test",
                "transport": "streamable_http",
                "headers": {
                    "sx-jwt": "eyJhbGciOiJIUzI1NiJ9.eyJpYXQiOjE3ODM5NTE3MDYsInN1YiI6IntcImlzdXVlZEF0XCI6MTc4Mzk1MTcwNjY3NCxcIm5pY2tOYW1lXCI6XCLoiJLmlrDog5xcIixcInVzZXJOYW1lXCI6XCJzaHV4aW5zaGVuZ1wiLFwidXNlcklkXCI6XCIxOTIyODQyOTI1MzQwMDI0ODMyXCIsXCJvcmdJZFwiOlwiMVwiLFwiX194X19cIjpcInJOU0N0OGZ0ZUlFU3BSdVoyRExHL1E9PVwifSIsImV4cCI6MTc4Mzk3NzYyNn0.dwOShoTrKh5eQXDVKeFGzt8W6chn7Rohozd8X3ej3Ek"
                }
            }
        })
    tools = await mcp_client.get_tools()
    return tools
def async_to_sync_tool(async_tool):

    def sync_func(**kwargs):
        return asyncio.run(
            async_tool.ainvoke(kwargs)
        )

    return StructuredTool.from_function(
        func=sync_func,
        name=async_tool.name,
        description=async_tool.description
    )





