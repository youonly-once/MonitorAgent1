from dependency_injector import containers, providers
from langchain_community.chat_models import ChatTongyi

from llm.tongyi_llm import get_llm, get_llm_with_tools


def get_llm_with_tools( settings, mcp_tools):
    llm = ChatTongyi(
        model="deepseek-v4-pro",
        api_key=settings.dashscope_api_key,
        streaming=True
    )

    return llm.bind_tools(mcp_tools)

class LLMContainer(containers.DeclarativeContainer):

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