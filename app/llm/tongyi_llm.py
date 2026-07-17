"""
通义千问（DashScope）LLM 工厂模块。

封装 ChatTongyi 的创建逻辑，并提供将 MCP 工具绑定到模型的能力。
"""

import os

from langchain_community.chat_models import ChatTongyi


def get_llm(settings):
    """
    创建基础的 ChatTongyi LLM 实例。

    创建前会清除可能影响直连的 HTTP 代理环境变量。

    Args:
        settings: 应用配置对象，需提供 dashscope_api_key。

    Returns:
        ChatTongyi: 配置好的通义千问模型实例，已启用流式输出。
    """
    os.environ.pop('HTTP_PROXY', None)
    os.environ.pop('HTTPS_PROXY', None)
    os.environ.pop('http_proxy', None)
    os.environ.pop('https_proxy', None)

    return ChatTongyi(
        model="deepseek-v4-flash",
        api_key=settings.dashscope_api_key,
        streaming=True
    )
def get_llm_with_tools(settings,tools:list):
    """
    创建已绑定 MCP 工具的 LLM 实例。

    先调用 get_llm 获取基础模型，再通过 bind_tools 将工具列表附加到模型上，
    使模型具备工具调用（function calling）能力。

    Args:
        settings: 应用配置对象。
        tools: MCP 工具对象列表。

    Returns:
        ChatTongyi: 已绑定工具的模型实例。
    """
    llm  = get_llm(settings)
    return llm.bind_tools(tools)
