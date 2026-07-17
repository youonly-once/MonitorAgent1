"""
RAG 容器模块。

负责管理 Embedding 模型、向量数据库连接以及 Retriever 的生命周期。
通过 DI 注入实现单例复用，避免每次请求重新创建连接。
"""

from dependency_injector import containers, providers

from app.config.settings import Settings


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


def create_vector_store(settings: Settings, embedding):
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


def create_retriever(vector_store):
    """
    创建 Retriever 实例。

    Args:
        vector_store: 向量存储实例。

    Returns:
        Retriever: 配置好的检索器实例，搜索 top-k=3。
    """
    return vector_store.as_retriever(search_kwargs={"k": 3})


class RagContainer(containers.DeclarativeContainer):
    """
    RAG 子容器。

    Attributes:
        settings: 外部注入的配置依赖。
        embedding: DashScope Embedding 单例。
        vector_store: Milvus 向量存储单例。
        retriever: LangChain Retriever 单例。
    """

    settings = providers.Dependency(instance_of=Settings)

    embedding = providers.Singleton(
        create_embedding,
        settings=settings,
    )

    vector_store = providers.Singleton(
        create_vector_store,
        settings=settings,
        embedding=embedding,
    )

    retriever = providers.Singleton(
        create_retriever,
        vector_store,
    )
