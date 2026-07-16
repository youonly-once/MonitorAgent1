import os

from langchain_community.chat_models import ChatTongyi

from app.config.settings import settings


def get_llm():
    os.environ.pop('HTTP_PROXY', None)
    os.environ.pop('HTTPS_PROXY', None)
    os.environ.pop('http_proxy', None)
    os.environ.pop('https_proxy', None)

    return ChatTongyi(
        model="deepseek-v4-pro",
        api_key=settings.dashscope_api_key,
        streaming=True
    )
def get_llm_with_tools(tools:list):
    llm  = get_llm()
    return llm.bind_tools(tools)
