"""
LLM 容器模块。

负责管理大语言模型实例的创建，以及将 MCP 工具绑定到模型上，
生成支持工具调用的 llm_with_tools 实例。
"""

from dependency_injector import containers, providers
from langchain_community.chat_models import ChatTongyi

from llm.tongyi_llm import get_llm, get_llm_with_tools
from prompts.engine import load_prompt_template_engine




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

    prompt_engine = providers.Singleton(
        load_prompt_template_engine,
        settings=settings
    )