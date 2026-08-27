"""
应用配置模块。

基于 Pydantic Settings 实现类型安全的配置加载，支持通过 YAML 文件
按环境（development / production / testing）区分配置。
"""

# config/settings.py

import os

from pydantic import BaseModel
from pydantic_settings import BaseSettings

from app.utils.loader import load_yaml


class MCPServerConfig(BaseModel):
    """
    单个 MCP 服务器的连接配置。

    Attributes:
        url: MCP 服务器的 HTTP/Streamable HTTP 端点地址。
        transport: 传输协议，默认为 "streamable_http"。
        headers: 请求头字典，用于身份验证等场景。
        group: 工具分组名称，用于分组路由。同一 group 下的工具在分组选择时一起加载。
            未配置时默认为服务器标识名称（即 mcp_servers 字典的键）。
        login_url: 登录接口 URL（可选，配置后将动态获取 token 写入 headers）。
        login_username: 登录用户名（login_url 配置后必填）。
        login_password: 登录密码明文（login_url 配置后必填，将使用 AES 加密后传输）。
        login_token_header: token 在响应和请求头中的名称，默认为 "sx-jwt"。
        login_aes_key: AES ECB 加密密钥，默认为 "Xis8sOSo389sjS90"。
        verify_ssl: 是否校验 SSL 证书，默认 True。
            当 MCP 服务器使用自签名证书时，可设为 False 以跳过证书校验。
            仅应在受信任的内网环境中关闭，生产公网服务务必保持开启。
    """
    url: str
    transport: str = "streamable_http"
    headers: dict[str, str] = {}
    group: str | None = None
    login_url: str | None = None
    login_username: str | None = None
    login_password: str | None = None
    enable: bool  = False
    login_token_header: str = "sx-jwt"
    login_aes_key: str = "Xis8sOSo389sjS90"
    verify_ssl: bool = True


class LLMConfig(BaseModel):
    """
    单个大语言模型的配置。

    Attributes:
        provider: 模型提供方，决定使用哪个 LangChain 聊天模型类。
            支持：
            - "openai"：OpenAI 官方或任意 OpenAI 兼容服务（DashScope / DeepSeek / Moonshot 等），默认。
            - "dashscope"：通义千问原生 SDK（langchain_community.chat_models.tongyi.ChatTongyi）。
            - "ollama"：本地 Ollama 服务（langchain_ollama.ChatOllama）。
            - "anthropic"：Anthropic Claude（langchain_anthropic.ChatAnthropic）。
            - "google"：Google Gemini（langchain_google_genai.ChatGoogleGenerativeAI）。
        model: 模型名称（如 kimi-k2.7-code, qwen2.5-7b-instruct, llama3.1）。
        api_key: 模型 API 密钥。
        base_url: API 基础 URL，可为 None（使用默认 URL）。
        streaming: 是否启用流式输出，默认 True。
        temperature: 温度参数，控制输出随机性，默认 0.7。
        max_tokens: 最大输出 token 数，默认 4096。
        max_context_tokens: 模型支持的最大上下文窗口 token 数。
            启用上下文压缩时，router 会基于此值 + max_tokens 计算触发阈值。
            留空时使用 fallback（128000）。
        compact_threshold_ratio: 触发压缩的阈值比例，默认 0.85。
            实际触发阈值 = (max_context_tokens - max_tokens) * ratio，
            预留出 max_tokens 给模型输出。
        keep_last_messages: 压缩时始终保留的最近消息条数，默认 4。
        reasoning: OpenAI Reasoning API 参数，仅用于 OpenAI 标准模型。
            effort: 推理努力程度，可选 "low", "medium", "high"，默认 None。
            summary: 摘要类型，可选 "auto", "concise", "detailed"，默认 "auto"。
        stream_options: 流式选项，如 {"include_usage": True}。
        extra_body: 额外请求体参数，传递给底层 API。
        model_kwargs: 模型额外参数字典，与 reasoning/stream_options/extra_body 合并。
        max_completion_tokens: 最大完成 token 数（OpenAI Reasoning/Thinking 模型专用）。
            与 max_tokens 不同，该参数限制的是最终输出 token 数，不包含思考过程 token。
            仅部分模型（如 o-series、火山豆包思考模型、通义千问思考模式）支持。
        thinking: 是否启用思考模式（Reasoning/Thinking）。
            支持两种格式：
            - 布尔值：true / false，标准 OpenAI thinking 开关
            - 对象：如 {"type": "enabled"}，火山引擎等平台的专有格式
            设为启用时模型会先生成思考过程再输出答案，思考内容不包含在最终回答中。
            与 reasoning 字段的区别：thinking 是思考模式开关，reasoning 是 OpenAI 标准结构化参数对象。
        proxy: HTTP 代理地址（如 http://172.16.10.5:7890），用于访问外网 LLM 服务。
            留空或 None 时不走代理；本地服务（如 Ollama）无需配置。
    """
    provider: str = "openai"
    model: str
    api_key: str | None = None
    base_url: str | None = None
    streaming: bool = True
    temperature: float = 0.7
    max_tokens: int = 4096
    max_context_tokens: int = 128000
    compact_threshold_ratio: float = 0.85
    keep_last_messages: int = 4
    reasoning: dict | bool | None = None
    stream_options: dict | None = None
    extra_body: dict | None = None
    model_kwargs: dict = {}
    max_completion_tokens: int | None = None
    thinking: dict | bool | None = None
    proxy: str | None = None


class RerankConfig(BaseModel):
    """
    重排序（Rerank）模型配置。

    重排序模型对初始检索结果进行二次打分排序，显著提升搜索精度。
    典型流程：先通过向量检索获取 20-50 个候选文档，再通过重排序筛选 Top N。

    Attributes:
        provider: 重排序模型提供方，支持：
            - "dashscope"：阿里云 DashScope（通过 /reranks 接口），默认。
        model: 重排序模型名称（如 qwen3-rerank, gte-rerank-v2）。
        api_key: API 密钥，从 DashScope 控制台获取。
        base_url: API 基础 URL（如 https://{workspace_id}.cn-beijing.maas.aliyuncs.com/compatible-api/v1）。
        top_n: 重排序后返回的最大文档数，None 时返回全部排序结果。
        instruct: 排序策略指令（英文），引导模型使用不同排序策略。
            可选值：
            - 默认（不设置）：问答检索，侧重于找到答案
            - "Retrieve semantically similar text."：语义相似度匹配
            - "Given a web search query, retrieve relevant passages that answer the query."：问答检索
        proxy: HTTP 代理地址（如 http://172.16.10.5:7890），用于访问外网服务。
            留空或 None 时不走代理。
        enable: 是否启用重排序功能，默认 False。
    """
    provider: str = "dashscope"
    model: str = "qwen3-rerank"
    api_key: str | None = None
    base_url: str | None = None
    top_n: int | None = None
    instruct: str | None = None
    proxy: str | None = None
    enable: bool = False


class EmbeddingConfig(BaseModel):
    """
    嵌入模型配置。

    Attributes:
        provider: 嵌入模型提供方，支持：
            - "ollama"：本地 Ollama 服务（langchain_ollama.OllamaEmbeddings），默认。
            - "dashscope"：阿里云 DashScope（langchain_community.embeddings.DashScopeEmbeddings）。
            - "openai"：OpenAI 官方或兼容服务（langchain_openai.OpenAIEmbeddings）。
            - "sentence_transformers"：Sentence Transformers（langchain_community.embeddings.SentenceTransformerEmbeddings）。
        model_name: 嵌入模型名称（如 qwen3-embedding:8b, text-embedding-3-small）。
        base_url: API 基础 URL，可为 None（使用默认 URL）。
        api_key: API 密钥，可为 None（Ollama 本地服务不需要）。
        model_kwargs: 模型额外参数字典。
        proxy: HTTP 代理地址（如 http://172.16.10.5:7890），用于访问外网 Embedding 服务。
            留空或 None 时不走代理；本地服务（如 Ollama）无需配置。
    """
    provider: str = "ollama"
    model_name: str = "qwen3-embedding:8b"
    base_url: str | None = None
    api_key: str | None = None
    model_kwargs: dict = {}
    proxy: str | None = None


class Settings(BaseSettings):
    """
    全局应用配置类。

    Attributes:
        dashscope_api_key: 阿里云 DashScope（通义千问）API 密钥，作为默认密钥。
        llms: 多模型配置字典，键为模型标识，值为 LLMConfig 配置对象或字符串（default_llm 指向默认模型）。
        embedding: 嵌入模型配置，支持 ollama / dashscope / openai / sentence_transformers。
        mcp_servers: MCP 服务器映射，键为服务标识，值为连接配置。
        CHECKPOINTER_TYPE: LangGraph 检查点类型，支持 memory / sqlite / postgres。
        SQLITE_PATH: SQLite 数据库文件路径。
        API_HOST: FastAPI 服务监听地址。
        API_PORT: FastAPI 服务监听端口。
        LOG_LEVEL: 日志级别。
        VECTOR_STORE_TYPE: 向量数据库类型，支持 milvus / chroma。
        RETRIEVER_TOP_K: 检索返回的最大文档数。
        RETRIEVER_SCORE_THRESHOLD: 相似度分数阈值，低于该值的结果将被过滤（0~1）。
        MILVUS_HOST: Milvus 向量数据库主机地址。
        MILVUS_PORT: Milvus 向量数据库端口。
        MILVUS_COLLECTION_NAME: Milvus 集合名称。
        CHROMA_PERSIST_DIRECTORY: Chroma 本地持久化目录。
        CHROMA_COLLECTION_NAME: Chroma 集合名称。
    """
    # 大模型
    llms: dict[str, LLMConfig|str] = {}
    # 嵌入模型
    embedding: EmbeddingConfig = EmbeddingConfig()
    # 重排序模型
    rerank: RerankConfig = RerankConfig()
    # MCP服务
    mcp_servers: dict[str, MCPServerConfig]
    # LangGraph checkpoint
    CHECKPOINTER_TYPE: str = "memory"
    SQLITE_PATH: str = "./data/checkpoints.db"
    # API
    API_HOST: str = "127.0.0.1"
    API_PORT: int = 8000
    LOG_LEVEL: str = "INFO"
    LOG_FILE_PATH: str = "app/logs/app.log"
    # 向量数据库类型（milvus / chroma）
    VECTOR_STORE_TYPE: str = "milvus"
    # Retriever 检索参数
    RETRIEVER_TOP_K: int = 3
    RETRIEVER_SCORE_THRESHOLD: float = 0.1
    # Milvus 向量数据库
    MILVUS_HOST: str = "localhost"
    MILVUS_PORT: int = 19530
    MILVUS_URI: str = "./data/rag.db"
    MILVUS_COLLECTION_NAME: str = "iot_agent_docs"

    def get_milvus_collection_names(self) -> list[str]:
        """
        解析 MILVUS_COLLECTION_NAME 配置，返回集合名称列表。

        支持逗号分隔多个集合名称，例如 "docs,knowledge,faq"。
        单集合（默认）时返回仅含一个元素的列表，保持向后兼容。

        Returns:
            list[str]: 集合名称列表，已去除空格和空字符串。
        """
        return [name.strip() for name in self.MILVUS_COLLECTION_NAME.split(",") if name.strip()]
    # Chroma 向量数据库
    CHROMA_PERSIST_DIRECTORY: str = "./data/chroma"
    CHROMA_COLLECTION_NAME: str = "iot_agent_docs"
    # 工具分组路由
    TOOL_GROUP_ENABLED: bool = True
    # 工具分组选择时注入的摘要工具数量上限（每组最多展示的工具数）
    TOOL_GROUP_SUMMARY_MAX_TOOLS: int = 15
    # 提示词模板
    PROMPT_TEMPLATE_DIR: str = "app/agent/prompts"
    AGENT_NAME: str = "IoT Agent"
    # JWT 认证
    SECRET_KEY: str = "change-me-in-production-please-use-a-strong-random-key"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 120
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    JWT_ALGORITHM: str = "HS256"
    # 用户库（独立于 checkpointer）
    AUTH_DB_TYPE: str = "sqlite"
    AUTH_DB_PATH: str = "./data/auth.db"
    AUTH_DB_HOST: str = "localhost"
    AUTH_DB_PORT: int = 5432
    AUTH_DB_USER: str = "postgres"
    AUTH_DB_PASSWORD: str = ""
    AUTH_DB_NAME: str = "iot_auth"
    # 初始管理员
    INIT_ADMIN_USERNAME: str = "admin"
    INIT_ADMIN_PASSWORD: str = "12345678"

def load_settings() -> Settings:
    """
    根据当前 APP_ENV 环境变量加载对应环境的配置。

    读取 config/config.{APP_ENV}.yaml 并映射到 Settings 模型。

    Returns:
        Settings: 类型安全且已校验的应用配置实例。
    """
    app_env = os.getenv("APP_ENV", "development")
    config = load_yaml(f"app/core/config/yaml/{app_env}.yaml")
    return Settings(**config)

