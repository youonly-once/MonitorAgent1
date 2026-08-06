"""
RAG 容器模块。

负责管理 Embedding 模型、向量数据库连接以及 Retriever 的生命周期。
通过 DI 注入实现单例复用，避免每次请求重新创建连接。
支持通过 VECTOR_STORE_TYPE 配置在 milvus / chroma 之间切换。
"""

from dependency_injector import containers, providers

from app.core.config.settings import Settings


def create_embedding(settings: Settings):
    """
    根据配置创建 Embedding 模型实例。

    支持多种嵌入模型提供方：
    - ollama：本地 Ollama 服务
    - dashscope：阿里云 DashScope
    - openai：OpenAI 官方或兼容服务
    - sentence_transformers：Sentence Transformers 本地模型

    当 EmbeddingConfig.proxy 配置代理地址时，对需要外网访问的 provider
    （openai / dashscope）启用代理；本地 provider（ollama / sentence_transformers）不走代理。

    Args:
        settings: 应用配置对象，包含 embedding 配置（含 proxy 字段）。

    Returns:
        Embeddings: 配置好的 Embedding 模型实例。
    """
    from app.core.llm.llm_factory import build_http_client

    config = settings.embedding
    # 从 EmbeddingConfig.proxy 读取代理（仅对该 embedding 实例生效）
    proxy = getattr(config, "proxy", None)
    http_client = build_http_client(proxy) if proxy else None

    if config.provider == "ollama":
        from langchain_ollama import OllamaEmbeddings

        kwargs = {"model": config.model_name}
        if config.base_url:
            kwargs["base_url"] = config.base_url
        if config.model_kwargs:
            kwargs.update(config.model_kwargs)
        return OllamaEmbeddings(**kwargs)

    elif config.provider == "dashscope":
        from langchain_community.embeddings import DashScopeEmbeddings

        kwargs = {}
        if config.api_key:
            kwargs["dashscope_api_key"] = config.api_key
        if config.model_name:
            kwargs["model"] = config.model_name
        if config.model_kwargs:
            kwargs.update(config.model_kwargs)
        # DashScope SDK 底层 requests 读取环境变量，无法通过 http_client 注入
        # 使用显式赋值（覆盖已有值）确保 DashScope 走代理
        # 副作用：进程内其他读取环境变量的 HTTP 客户端也会走代理，
        # 但 MCP/checkpointer 等均用 httpx（不读环境变量），实际无影响
        if proxy:
            import os
            os.environ["HTTP_PROXY"] = proxy
            os.environ["HTTPS_PROXY"] = proxy
            # 排除内网地址，避免 MCP 等内网服务误走代理（保险措施）
            os.environ.setdefault("NO_PROXY", "localhost,127.0.0.1,host.docker.internal")
        return DashScopeEmbeddings(**kwargs)

    elif config.provider == "openai":
        from langchain_openai import OpenAIEmbeddings

        kwargs = {"model": config.model_name}
        if config.base_url:
            kwargs["base_url"] = config.base_url
        if config.api_key:
            kwargs["api_key"] = config.api_key
        if config.model_kwargs:
            kwargs.update(config.model_kwargs)
        # OpenAIEmbeddings 底层 httpx，直接注入 http_client
        if http_client is not None:
            kwargs["http_client"] = http_client
        return OpenAIEmbeddings(**kwargs)

    elif config.provider == "sentence_transformers":
        from langchain_community.embeddings import SentenceTransformerEmbeddings

        kwargs = {"model_name": config.model_name}
        if config.model_kwargs:
            kwargs.update(config.model_kwargs)
        return SentenceTransformerEmbeddings(**kwargs)

    else:
        raise ValueError(f"不支持的嵌入模型提供方: {config.provider}")


def create_milvus_store(settings: Settings, embedding):
    """
    创建 Milvus 向量存储实例。

    支持两种连接模式：
    1. 本地文件模式（Milvus Lite）：通过 MILVUS_URI 配置本地数据库文件路径
    2. 远程服务模式：通过 MILVUS_HOST 和 MILVUS_PORT 连接远程 Milvus 服务

    判断逻辑：
    - 如果配置了 MILVUS_URI（非空字符串），使用本地文件模式
    - 否则使用远程服务模式

    注意：langchain_milvus.Milvus 类未实现 _select_relevance_score_fn 方法，
    导致使用 similarity_score_threshold 搜索类型时抛出 "No index params provided" 错误。
    因此创建自定义子类实现该方法，支持 L2 和 COSINE 两种距离度量的分数转换。

    Args:
        settings: 应用配置对象，包含 Milvus 连接参数。
        embedding: Embedding 模型实例。

    Returns:
        Milvus: Milvus 向量存储实例。
    """
    from langchain_milvus import Milvus

    class MilvusWithRelevanceScore(Milvus):
        """
        自定义 Milvus 子类，实现 _select_relevance_score_fn 方法。

        支持 L2 和 COSINE 两种距离度量的相似度分数转换：
        - L2 距离：分段线性函数，适应不同范围的距离值
        - COSINE 距离：分数 = 1 - distance，范围 [0, 1]
        """

        def _select_relevance_score_fn(self):
            """
            根据 metric_type 返回对应的相似度分数转换函数。

            Returns:
                Callable[[float], float]: 将距离转换为相似度分数的函数，分数越高越相似。
            """
            metric_type = "L2"

            if self._index_param_map:
                vector_field = self._as_list(self._vector_field)[0]
                index_params = self._index_param_map.get(vector_field, {})
                if "metric_type" in index_params:
                    metric_type = index_params["metric_type"].upper()
            elif self.index_params:
                index_params_list = self._as_list(self.index_params)
                if index_params_list and "metric_type" in index_params_list[0]:
                    metric_type = index_params_list[0]["metric_type"].upper()

            def l2_distance_to_score(distance: float) -> float:
                if distance <= 0:
                    return 1.0
                if distance < 1.0:
                    return 1.0 - distance * 0.5
                if distance < 5.0:
                    return 1.0 - distance * 0.15
                if distance < 10.0:
                    return 1.0 - distance * 0.08
                return max(0.0, 1.0 - distance * 0.05)

            def cosine_distance_to_score(distance: float) -> float:
                return 1.0 - distance

            if metric_type == "COSINE" or metric_type == "IP":
                return cosine_distance_to_score
            else:
                return l2_distance_to_score

    collection_name = settings.MILVUS_COLLECTION_NAME
    milvus_uri = getattr(settings, "MILVUS_URI", None)

    if milvus_uri:
        connection_args = {"uri": milvus_uri}
        print(f"[INFO] 使用 Milvus 本地文件模式: {milvus_uri}")
    else:
        connection_args = {
            "host": settings.MILVUS_HOST,
            "port": settings.MILVUS_PORT,
        }
        print(f"[INFO] 使用 Milvus 远程服务模式: {settings.MILVUS_HOST}:{settings.MILVUS_PORT}")

    vector_store = MilvusWithRelevanceScore(
        embedding_function=embedding,
        connection_args=connection_args,
        collection_name=collection_name,
        index_params={"index_type": "FLAT", "metric_type": "L2"},
    )
    return vector_store


def create_chroma_store(settings: Settings, embedding):
    """
    创建 Chroma 向量存储实例。

    使用本地持久化目录存储数据，首次调用时会创建集合并插入测试数据。
    适合开发/原型环境，无需额外部署服务。

    注意：Windows 上 chromadb 1.x 的 Rust 绑定存在 access violation bug，
    因此强制使用 Python 版本的 SegmentAPI。

    Args:
        settings: 应用配置对象，包含 Chroma 持久化目录与集合名称。
        embedding: Embedding 模型实例。

    Returns:
        Chroma: Chroma 向量存储实例。
    """
    import os

    from langchain_chroma import Chroma

    os.makedirs(settings.CHROMA_PERSIST_DIRECTORY, exist_ok=True)
    #chroma_settings = ChromaSettings(chroma_api_impl="chromadb.api.segment.SegmentAPI")
    return Chroma.from_texts(
        texts=["测试"],
        embedding=embedding,
        persist_directory=settings.CHROMA_PERSIST_DIRECTORY,
        collection_name=settings.CHROMA_COLLECTION_NAME,
       # client_settings=chroma_settings,
    )


def create_retriever(settings: Settings, vector_store):
    """
    创建 Retriever 实例。

    使用 similarity_score_threshold 检索策略，只有相似度高于阈值的文档才会被返回。

    Args:
        settings: 应用配置对象，包含 RETRIEVER_TOP_K 和 RETRIEVER_SCORE_THRESHOLD。
        vector_store: 向量存储实例。

    Returns:
        Retriever: 配置好的检索器实例。
    """
    return vector_store.as_retriever(
        search_type="similarity_score_threshold",
        search_kwargs={
            "k": settings.RETRIEVER_TOP_K,
            "score_threshold": settings.RETRIEVER_SCORE_THRESHOLD,
        },
    )


class RagContainer(containers.DeclarativeContainer):
    """
    RAG 子容器。

    Attributes:
        settings: 外部注入的配置依赖。
        embedding: DashScope Embedding 单例。
        milvus_store: Milvus 向量存储单例。
        chroma_store: Chroma 向量存储单例。
        vector_store: 根据 VECTOR_STORE_TYPE 动态选择的向量存储单例。
        retriever: LangChain Retriever 单例。
    """

    settings = providers.Dependency(instance_of=Settings)

    embedding = providers.Singleton(
        create_embedding,
        settings=settings,
    )

    milvus_store = providers.Singleton(
        create_milvus_store,
        settings=settings,
        embedding=embedding,
    )

    chroma_store = providers.Singleton(
        create_chroma_store,
        settings=settings,
        embedding=embedding,
    )

    # 根据 settings.VECTOR_STORE_TYPE 动态选择向量库
    # 未被选中的分支（Singleton）不会实例化，因此不会建立无用连接
    vector_store = providers.Selector(
        settings.provided.VECTOR_STORE_TYPE,
        milvus=milvus_store,
        chroma=chroma_store,
    )

    retriever = providers.Singleton(
        create_retriever,
        settings=settings,
        vector_store=vector_store,
    )
