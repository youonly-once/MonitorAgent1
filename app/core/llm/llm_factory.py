"""
大语言模型工厂模块。

按 LLMConfig.provider 路由到不同的 LangChain ChatModel 实现，
支持 OpenAI 兼容服务、阿里 DashScope、Ollama、Anthropic、Google Gemini 等。

各 provider 的实现细节在 _build_xxx_instance 函数中；
新增 provider 时只需新增一个 builder 并在 PROVIDER_BUILDERS 中注册。
"""

from typing import Callable, Dict, Optional

from langchain_core.language_models import BaseChatModel
import logging
# 各 provider 构造函数字典，键为 provider 标识，值为 builder 函数
PROVIDER_BUILDERS: Dict[str, Callable[..., BaseChatModel]] = {}
_logger = logging.getLogger(__name__)

def build_http_client(proxy: Optional[str]):
    """
    根据代理地址构造 httpx Client，用于 OpenAI / DashScope 等 HTTP 客户端注入。

    内网代理通常使用自签名或无证书，统一关闭 SSL 校验（verify=False）。
    仅对需要外网访问的 provider 使用，不影响本地服务（如 Ollama）。

    Args:
        proxy: HTTP 代理地址（如 http://172.16.10.5:7890），为空或 None 时返回 None。

    Returns:
        httpx.Client | None: 已配置代理的 Client 实例；未配置代理时返回 None，
            由 SDK 使用默认 Client。
    """
    if not proxy:
        return None
    import httpx
    return httpx.Client(proxy=proxy, verify=False)


def register_provider(name: str):
    """
    装饰器：注册 provider 构造器。

    使用示例::

        @register_provider("openai")
        def _build_openai(cfg):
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
def _build_openai(config) -> BaseChatModel:
    """
    构造 OpenAI 兼容的 ChatModel 实例。

    适用于 OpenAI 官方以及所有兼容 OpenAI 接口的服务
    （DashScope compatible-mode、DeepSeek、Moonshot 等）。

    当 LLMConfig.proxy 配置代理地址时，构造 httpx Client 注入 ChatOpenAI，
    仅影响该模型实例，不波及其他 HTTP 请求。

    Args:
        config: LLMConfig 实例，proxy 字段用于配置外网代理。

    Returns:
        BaseChatModel: ChatOpenAI 实例。
    """
    from langchain_openai import ChatOpenAI

    extra_body = dict(config.extra_body or {})
    if config.max_completion_tokens is not None:
        extra_body["max_completion_tokens"] = config.max_completion_tokens
    if config.thinking is not None:
        extra_body["thinking"] = config.thinking

    kwargs = {
        "model": config.model,
        "api_key": config.api_key,
        "base_url": config.base_url,
        "streaming": config.streaming,
        "temperature": config.temperature,
        "max_tokens": config.max_tokens,
        "reasoning": config.reasoning,
        "stream_options": config.stream_options,
        "extra_body": extra_body,
        "model_kwargs": config.model_kwargs,
    }
    # 从 LLMConfig.proxy 读取代理，配置时构造 httpx Client 注入 ChatOpenAI
    # http_client = build_http_client(getattr(config, "proxy", None))
    # if http_client is not None:
    #     kwargs["http_client"] = http_client
    return ChatOpenAI(**kwargs)


@register_provider("dashscope")
def _build_dashscope(config) -> BaseChatModel:
    """
    构造通义千问原生 SDK ChatModel 实例。

    走 DashScope 官方 dashscope SDK（而非 OpenAI 兼容层），
    适合需要使用 DashScope 专属功能（如部分早期模型）的场景。

    Args:
        config: LLMConfig 实例。

    Returns:
        BaseChatModel: ChatTongyi 实例。
    """
    from langchain_community.chat_models.tongyi import ChatTongyi

    return ChatTongyi(
        **config.model_dump(exclude_none=True)
    )


@register_provider("ollama")
def _build_ollama(config) -> BaseChatModel:
    """
    构造本地 Ollama ChatModel 实例。

    Ollama 通过本地 HTTP 服务暴露 API，使用 base_url 字段指定服务地址
    （如 http://localhost:11434）。api_key 字段在本地部署下通常可省略。

    Args:
        config: LLMConfig 实例。

    Returns:
        BaseChatModel: ChatOllama 实例。
    """
    from langchain_ollama import ChatOllama

    return ChatOllama(
        **config.model_dump(exclude_none=True)
    )


@register_provider("anthropic")
def _build_anthropic(config) -> BaseChatModel:
    """
    构造 Anthropic Claude ChatModel 实例。

    Args:
        config: LLMConfig 实例。

    Returns:
        BaseChatModel: ChatAnthropic 实例。
    """
    from langchain_anthropic import ChatAnthropic

    return ChatAnthropic(
        **config.model_dump(exclude_none=True)
    )


@register_provider("google")
def _build_google(config) -> BaseChatModel:
    """
    构造 Google Gemini ChatModel 实例。

    Google Gemini 通过 google_api_key 鉴权，与通用 api_key 概念一致。

    Args:
        config: LLMConfig 实例。

    Returns:
        BaseChatModel: ChatGoogleGenerativeAI 实例。
    """
    from langchain_google_genai import ChatGoogleGenerativeAI

    return ChatGoogleGenerativeAI(
        model=config.model,
        google_api_key=config.api_key,
        temperature=config.temperature,
        max_output_tokens=config.max_tokens,
    )


def build_chat_model(config) -> BaseChatModel:
    """
    根据 LLMConfig.provider 分发到对应的 builder 创建模型实例。

    Args:
        config: LLMConfig 实例，proxy 字段由各 builder 自行读取。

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
            f"未支持的 LLM provider: '{config.provider}'，当前已注册：{supported}"
        )
    return builder(config)


def create_llm_instance(llm_config):
    """
    根据 LLMConfig 创建单个 LLM 实例（按 provider 路由）。

    Args:
        llm_config: LLMConfig 对象，proxy 字段由各 provider 自行处理。

    Returns:
        BaseChatModel: 配置好的模型实例。
    """
    return build_chat_model(llm_config)


def create_llm_with_tools(llm_config, mcp_tools, extra_tools=None):
    """
    根据 LLMConfig 创建已绑定工具的 LLM 实例（按 provider 路由）。

    Args:
        llm_config: LLMConfig 对象，proxy 字段由各 provider 自行处理。
        mcp_tools: MCP 工具对象列表。
        extra_tools: 额外工具对象列表（如 RAG 检索工具），会与 mcp_tools 合并。

    Returns:
        BaseChatModel: 已绑定工具的模型实例。
    """
    llm = build_chat_model(llm_config)
    all_tools = list(mcp_tools or [])
    if extra_tools:
        all_tools.extend(extra_tools)
    return llm.bind_tools(all_tools)


def create_base_llms_factory(settings, mcp_tools=None, extra_tools=None):
    """
    根据配置创建所有基础模型实例（不绑定工具），用于分组路由的动态 bind_tools。

    分组路由模式下，工具在运行时根据 state["selected_groups"] 动态绑定，
    而非启动时一次性 bind_tools。因此需要保留未绑定工具的基础模型实例。

    Args:
        settings: 应用配置对象，需包含 llms 字典。
        mcp_tools: MCP 工具对象列表（保留参数签名兼容，实际不使用）。
        extra_tools: 额外工具对象列表（保留参数签名兼容，实际不使用）。

    Returns:
        dict: 模型标识到基础模型实例的映射，包含 default_llm 字符串键。
    """
    llms = {}
    if settings.llms:
        for model_key, llm_config in settings.llms.items():
            if isinstance(llm_config, str):
                llms[model_key] = llm_config
                continue
            _logger.info("创建基础模型（不绑工具）：model=%s, base_url=%s",
                         llm_config.model, llm_config.base_url)
            llms[model_key] = build_chat_model(llm_config)
    return llms
