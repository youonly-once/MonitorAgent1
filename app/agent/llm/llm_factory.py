"""
大语言模型工厂模块。

按 LLMConfig.provider 路由到不同的 LangChain ChatModel 实现，
支持 OpenAI 兼容服务、阿里 DashScope、Ollama、Anthropic、Google Gemini 等。

各 provider 的实现细节在 _build_xxx_instance 函数中；
新增 provider 时只需新增一个 builder 并在 PROVIDER_BUILDERS 中注册。
"""

from typing import Callable, Dict

from langchain_core.language_models import BaseChatModel


# 各 provider 构造函数字典，键为 provider 标识，值为 builder 函数
PROVIDER_BUILDERS: Dict[str, Callable[..., BaseChatModel]] = {}


def register_provider(name: str):
    """
    装饰器：注册 provider 构造器。

    使用示例::

        @register_provider("openai")
        def _build_openai(cfg, default_api_key, default_base_url):
            ...

    Args:
        name: provider 标识，需与 LLMConfig.provider 字符串一致。

    Returns:
        Callable: 装饰器函数。
    """
    def decorator(func: Callable[..., BaseChatModel]) -> Callable[..., BaseChatModel]:
        PROVIDER_BUILDERS[name.lower()] = func
        return func
    return decorator


def _resolve_provider(config) -> str:
    """
    获取归一化后的 provider 名称。

    Args:
        config: LLMConfig 实例。

    Returns:
        str: 小写的 provider 名称，未配置时返回 "openai"。
    """
    return (config.provider or "openai").lower()


@register_provider("openai")
def _build_openai(config, default_api_key: str, default_base_url: str | None = None) -> BaseChatModel:
    """
    构造 OpenAI 兼容的 ChatModel 实例。

    适用于 OpenAI 官方以及所有兼容 OpenAI 接口的服务
    （DashScope compatible-mode、DeepSeek、Moonshot 等）。

    Args:
        config: LLMConfig 实例。
        default_api_key: 当 config.api_key 为空时使用的兜底密钥。
        default_base_url: 当 config.base_url 为空时使用的兜底 base_url。

    Returns:
        BaseChatModel: ChatOpenAI 实例。
    """
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(
        model=config.model,
        api_key=config.api_key or default_api_key,
        base_url=config.base_url or default_base_url,
        streaming=config.streaming,
        temperature=config.temperature,
        max_tokens=config.max_tokens,
        model_kwargs=config.model_kwargs,
    )


@register_provider("dashscope")
def _build_dashscope(config, default_api_key: str, default_base_url: str | None = None) -> BaseChatModel:
    """
    构造通义千问原生 SDK ChatModel 实例。

    走 DashScope 官方 dashscope SDK（而非 OpenAI 兼容层），
    适合需要使用 DashScope 专属功能（如部分早期模型）的场景。

    Args:
        config: LLMConfig 实例。
        default_api_key: 当 config.api_key 为空时使用的兜底密钥。
        default_base_url: 未使用，保留以统一签名。

    Returns:
        BaseChatModel: ChatTongyi 实例。
    """
    from langchain_community.chat_models.tongyi import ChatTongyi

    return ChatTongyi(
        model=config.model,
        dashscope_api_key=config.api_key or default_api_key,
        streaming=config.streaming,
        temperature=config.temperature,
        max_tokens=config.max_tokens,
        model_kwargs=config.model_kwargs,
    )


@register_provider("ollama")
def _build_ollama(config, default_api_key: str, default_base_url: str | None = None) -> BaseChatModel:
    """
    构造本地 Ollama ChatModel 实例。

    Ollama 通过本地 HTTP 服务暴露 API，使用 base_url 字段指定服务地址
    （如 http://localhost:11434）。api_key 字段在本地部署下通常可省略。

    Args:
        config: LLMConfig 实例。
        default_api_key: 当 config.api_key 为空时使用的兜底密钥（通常可空）。
        default_base_url: 当 config.base_url 为空时使用的兜底 base_url（默认 http://localhost:11434）。

    Returns:
        BaseChatModel: ChatOllama 实例。
    """
    from langchain_ollama import ChatOllama

    return ChatOllama(
        model=config.model,
        base_url=config.base_url or default_base_url or "http://localhost:11434",
        streaming=config.streaming,
        temperature=config.temperature,
        num_predict=config.max_tokens,
    )


@register_provider("anthropic")
def _build_anthropic(config, default_api_key: str, default_base_url: str | None = None) -> BaseChatModel:
    """
    构造 Anthropic Claude ChatModel 实例。

    Args:
        config: LLMConfig 实例。
        default_api_key: 当 config.api_key 为空时使用的兜底密钥。
        default_base_url: 未使用，保留以统一签名。

    Returns:
        BaseChatModel: ChatAnthropic 实例。
    """
    from langchain_anthropic import ChatAnthropic

    return ChatAnthropic(
        model=config.model,
        api_key=config.api_key or default_api_key,
        streaming=config.streaming,
        temperature=config.temperature,
        max_tokens=config.max_tokens,
        model_kwargs=config.model_kwargs,
    )


@register_provider("google")
def _build_google(config, default_api_key: str, default_base_url: str | None = None) -> BaseChatModel:
    """
    构造 Google Gemini ChatModel 实例。

    Google Gemini 通过 google_api_key 鉴权，与通用 api_key 概念一致。

    Args:
        config: LLMConfig 实例。
        default_api_key: 当 config.api_key 为空时使用的兜底密钥。
        default_base_url: 未使用，保留以统一签名。

    Returns:
        BaseChatModel: ChatGoogleGenerativeAI 实例。
    """
    from langchain_google_genai import ChatGoogleGenerativeAI

    return ChatGoogleGenerativeAI(
        model=config.model,
        google_api_key=config.api_key or default_api_key,
        temperature=config.temperature,
        max_output_tokens=config.max_tokens,
    )


def build_chat_model(config, default_api_key: str, default_base_url: str | None = None) -> BaseChatModel:
    """
    根据 LLMConfig.provider 分发到对应的 builder 创建模型实例。

    Args:
        config: LLMConfig 实例。
        default_api_key: 全局兜底 API 密钥。
        default_base_url: 全局兜底 base_url（适用于 OpenAI / Ollama）。

    Returns:
        BaseChatModel: 已实例化的聊天模型。

    Raises:
        ValueError: 当 provider 未注册时抛出。
    """
    provider = _resolve_provider(config)
    builder = PROVIDER_BUILDERS.get(provider)
    if builder is None:
        supported = ", ".join(sorted(PROVIDER_BUILDERS.keys()))
        raise ValueError(
            f"未支持的 LLM provider: '{config.provider}'，当前已注册: {supported}"
        )
    return builder(config, default_api_key, default_base_url)


def get_llm(settings):
    """
    创建基础的默认 LLM 实例（兼容旧接口）。

    使用 settings.default_llm 对应的配置创建模型。

    Args:
        settings: 应用配置对象。

    Returns:
        BaseChatModel: 配置好的模型实例，已启用流式输出。
    """
    if settings.llms:
        llm_config = settings.llms.get(settings.default_llm)
        if llm_config:
            return build_chat_model(
                llm_config,
                default_api_key=settings.dashscope_api_key,
            )
    # 兜底：使用硬编码的 OpenAI 兼容配置
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(
        model="kimi-k2.7-code",
        api_key=settings.dashscope_api_key,
        streaming=True,
        model_kwargs={"stream_options": {"include_usage": True}},
        base_url="https://llm-s5hs5unsdba8f9i3.cn-beijing.maas.aliyuncs.com/compatible-mode/v1",
    )


def get_llm_with_tools(settings, mcp_tools):
    """
    创建已绑定 MCP 工具的默认 LLM 实例（兼容旧接口）。

    Args:
        settings: 应用配置对象。
        mcp_tools: MCP 工具对象列表。

    Returns:
        BaseChatModel: 已绑定工具的模型实例。
    """
    llm = get_llm(settings)
    return llm.bind_tools(mcp_tools)


def create_llm_instance(llm_config, default_api_key, default_base_url=None):
    """
    根据 LLMConfig 创建单个 LLM 实例（按 provider 路由）。

    Args:
        llm_config: LLMConfig 对象。
        default_api_key: 默认 API 密钥。
        default_base_url: 默认 base_url。

    Returns:
        BaseChatModel: 配置好的模型实例。
    """
    return build_chat_model(llm_config, default_api_key, default_base_url)


def create_llm_with_tools(llm_config, default_api_key, mcp_tools, default_base_url=None):
    """
    根据 LLMConfig 创建已绑定工具的 LLM 实例（按 provider 路由）。

    Args:
        llm_config: LLMConfig 对象。
        default_api_key: 默认 API 密钥。
        mcp_tools: MCP 工具对象列表。
        default_base_url: 默认 base_url。

    Returns:
        BaseChatModel: 已绑定工具的模型实例。
    """
    llm = build_chat_model(llm_config, default_api_key, default_base_url)
    return llm.bind_tools(mcp_tools)
