"""
RAG 容器模块。

负责管理 Embedding 模型、向量数据库连接以及 Retriever 的生命周期。
通过 DI 注入实现单例复用，避免每次请求重新创建连接。
支持通过 VECTOR_STORE_TYPE 配置在 milvus / chroma 之间切换。
"""

from dependency_injector import containers, providers

from core.config.settings import Settings


def create_embedding(settings: Settings):
    """
    创建 DashScope Embedding 实例。

    Args:
        settings: 应用配置对象，需提供 dashscope_api_key。

    Returns:
        DashScopeEmbeddings: 配置好的 Embedding 模型实例。
    """
    from langchain_community.embeddings import DashScopeEmbeddings

    return DashScopeEmbeddings(dashscope_api_key=settings.dashscope_api_key)


def create_milvus_store(settings: Settings, embedding):
    """
    创建 Milvus 向量存储实例。

    首次调用时会创建集合并插入测试数据。生产环境中应从文件/数据库加载数据。

    Args:
        settings: 应用配置对象，包含 Milvus 连接参数。
        embedding: Embedding 模型实例。

    Returns:
        Milvus: Milvus 向量存储实例。
    """
    from langchain_milvus import Milvus

    return Milvus.from_texts(
        texts=["测试"],
        embedding=embedding,
        connection_args={
            "host": settings.MILVUS_HOST,
            "port": settings.MILVUS_PORT,
        },
        collection_name=settings.MILVUS_COLLECTION_NAME,
    )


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
    from chromadb.config import Settings as ChromaSettings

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
