"""
LLM 容器模块。

负责管理大语言模型实例的创建，以及将 MCP 工具绑定到模型上，
生成支持工具调用的 llm_with_tools 实例。
"""

from dependency_injector import containers, providers
from langchain_community.chat_models import ChatTongyi

from llm.tongyi_llm import get_llm, get_llm_with_tools


def get_llm_with_tools( settings, mcp_tools):
    """
    创建已绑定 MCP 工具的 ChatTongyi 实例。

    Args:
        settings: 应用配置对象，需提供 dashscope_api_key。
        mcp_tools: MCP 工具对象列表。

    Returns:
        ChatTongyi: 已绑定工具的模型实例。
    """
    llm = ChatTongyi(
        model="deepseek-v4-flash",
        api_key=settings.dashscope_api_key,
        streaming=True
    )

    return llm.bind_tools(mcp_tools)

class LLMContainer(containers.DeclarativeContainer):
    """
    LLM 子容器。

    Attributes:
        settings: 外部注入的配置依赖。
        mcp_tools: 外部注入的 MCP 工具列表依赖。
        llm: 基础大模型单例（未绑定工具）。
        llm_with_tools: 已绑定 MCP 工具的大模型单例。
    """

    settings = providers.Dependency()
    mcp_tools = providers.Dependency()

    llm = providers.Singleton(
        get_llm,
        settings=settings
    )


    llm_with_tools = providers.Singleton(
        get_llm_with_tools,
        settings=settings,
        mcp_tools=mcp_tools
    )