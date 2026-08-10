"""
RAG 检索工具模块。

提供两种 RAG 检索方式：
1. 工具模式（推荐）：通过 create_rag_tool 工厂函数创建工具，
   由 LLM 自主决定何时调用、传什么参数，检索结果以 ToolMessage 形式回流给 LLM。
2. 节点模式（保留）：通过 RetrieverNode 在图节点层面执行检索，
   作为备选路径保留，可按需切换。

支持可选的重排序（Rerank）服务：当 rerank_service 参数不为 None 时，
采用 "检索 + 重排序" 两阶段流程，先用向量检索获取更多候选文档，
再通过重排序模型筛选出最相关的 Top N 文档，显著提升检索精度。

使用闭包绑定 vector_store 和 rerank_service，实现依赖注入。
工具方法中的 score_threshold / k 参数由 LLM 决定是否覆盖。
"""

import logging

from langchain_core.tools import StructuredTool

_logger = logging.getLogger(__name__)


def create_rag_tool(
    vector_store,
    tool_name: str = "retrieve_weather_warning_knowledge",
    description: str | None = None,
    rerank_service=None,
):
    """
    创建 RAG 检索工具（闭包绑定 vector_store 和 rerank_service）。

    工厂函数通过闭包捕获 vector_store 和 rerank_service 实例，
    动态生成 LangChain 工具。工具的 score_threshold 和 k 参数定义在方法签名中
    （带默认值），由 LLM 自主决定是否覆盖，实现灵活的检索控制。

    当 rerank_service 不为 None 时，启用两阶段检索流程：
    1. 向量检索：获取 k * rerank_candidate_multiplier 个候选文档
    2. 重排序：通过 DashScope Rerank API 对候选文档重新打分
    3. 返回 top_n 个最相关文档

    Args:
        vector_store: LangChain VectorStore 实例，用于从向量数据库检索文档。
        tool_name: 工具名称，需在所有工具中唯一。默认 "retrieve_weather_warning_knowledge"。
        description: 工具描述，告诉 LLM 何时使用此工具。为 None 时使用默认描述。
        rerank_service: 重排序服务实例（DashScopeRerankService），为 None 时不启用重排序。
        rerank_top_n: 重排序后返回的最大文档数，默认 5。仅当 rerank_service 启用时生效。

    Returns:
        StructuredTool: 可被 LLM 绑定调用的工具实例。
    """

    # 重排序候选倍数：先多检索一些，再精筛
    _RERANK_CANDIDATE_MULTIPLIER = 4

    async def _rag_search(query: str, score_threshold: float = 0.7, k: int = 5) -> str:
        """
        执行 RAG 检索（可选重排序）。

        当 rerank_service 启用时，采用两阶段检索：
        1. 向量检索获取更多候选（k * _RERANK_CANDIDATE_MULTIPLIER）
        2. 重排序筛选出最相关的 rerank_top_n 个文档

        当 rerank_service 未启用时，直接使用向量检索结果。

        Args:
            query: 用户的检索查询，例如 "气象预警的流程"。
            score_threshold: 相似度分数阈值（0~1），仅返回高于此阈值的文档。
            k: 返回的最大文档数量。启用重排序时作为最终返回数量的参考。

        Returns:
            str: 检索到的相关文档内容，以换行分隔。
                若无结果则返回提示信息。
        """
        # 计算初始检索数量：启用重排序时多检索一些候选
        fetch_k = k
        effective_top_n = k
        if rerank_service:
            fetch_k = k * _RERANK_CANDIDATE_MULTIPLIER

        retriever = vector_store.as_retriever(
            search_type="similarity_score_threshold",
            search_kwargs={
                "k": fetch_k,
                "score_threshold": score_threshold,
            },
        )
        docs = await retriever.ainvoke(query)

        if not docs:
            return f"未检索到与 '{query}' 相关的文档（score_threshold={score_threshold}）"

        # 应用重排序
        if rerank_service and len(docs) > effective_top_n:
            _logger.info(
                "RAG 检索: 初始候选=%d, 重排序后=%d",
                len(docs),
                effective_top_n,
            )
            docs = await rerank_service.arerank_documents(
                query=query,
                documents=docs,
                top_n=effective_top_n,
            )

        if docs:
            context_text = "\n".join(doc.page_content for doc in docs)
            return f"检索到 {len(docs)} 条相关文档：\n{context_text}"
        else:
            return f"未检索到与 '{query}' 相关的文档（score_threshold={score_threshold}）"

    def _rag_search_sync(query: str, score_threshold: float = 0.7, k: int = 5) -> str:
        """
        同步路径（仅供兼容，不应在异步上下文中被调用）。

        Args:
            query: 用户的检索查询。
            score_threshold: 相似度分数阈值。
            k: 返回的最大文档数量。

        Returns:
            str: 检索到的相关文档内容。

        Raises:
            RuntimeError: 在异步事件循环中调用时抛出。
        """
        import asyncio
        loop = asyncio.get_event_loop()
        if loop.is_running():
            raise RuntimeError(
                "不能在异步事件循环中调用同步版本，"
                "请使用 ainvoke() 或确保使用异步执行路径"
            )
        return loop.run_until_complete(_rag_search(query, score_threshold, k))

    default_description = (
        "根据用户的查询，从知识库中检索气象预警最相关的信息来回答问题。"
        "当用户询问气象预警相关问题时，必须使用此工具获取知识背景。"
    )

    return StructuredTool.from_function(
        func=_rag_search_sync,
        coroutine=_rag_search,
        name=tool_name,
        description=description or default_description,
    )


async def _rag_search_legacy(query: str, score_threshold: float = 0.7, k: int = 5):
    """
    旧版占位实现（保留用于参考）。

    Args:
        query: 输入内容，例如 "气象预警的流程"。
        score_threshold: 相似度分数阈值。
        k: 返回的最大文档数。

    Returns:
        str: 相关文档（当前为空实现）。
    """
    # 用于模型判断是否需要 retrieval，实际用 router 判断走 retrieval 节点
    return
