from langchain_community.chat_models import ChatTongyi
from app.config.settings import settings


def get_llm():

    return ChatTongyi(
        model="deepseek-v4-pro",
        api_key=settings.dashscope_api_key
    )