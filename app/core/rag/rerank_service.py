"""
重排序（Rerank）服务模块。

基于阿里云百炼（DashScope）重排序 API 实现文档重排序功能。
支持 qwen3-rerank 模型，对初始检索结果进行二次打分排序，
显著提升 RAG 系统的检索精度。

提供两种调用方式：
1. DashScope SDK 方式：使用 dashscope.TextReRank.call()
2. HTTP API 方式：通过 httpx 直接调用 /reranks 接口（支持代理）

典型流程：向量检索 → 获取候选文档 → Rerank 重排序 → 返回 Top N
"""

import logging
from typing import Any

from langchain_core.documents import Document

from app.core.config.settings import RerankConfig

_logger = logging.getLogger(__name__)


class DashScopeRerankService:
    """
    DashScope 重排序服务。

    通过阿里云百炼的重排序 API 对文档列表进行相关性排序。
    支持通过代理访问外网 API，支持自定义排序策略指令（instruct）。

    Attributes:
        config: RerankConfig 配置对象。
        _http_client: httpx 客户端实例（支持代理）。
    """

    def __init__(self, config: RerankConfig):
        """
        初始化重排序服务。

        Args:
            config: RerankConfig 配置对象，包含模型名称、API Key、Base URL 等。
        """
        self.config = config
        self._http_client = None
        self._init_http_client()

    def _init_http_client(self):
        """
        初始化 httpx 客户端。

        当配置了代理时，创建带代理的 httpx Client；否则使用默认客户端。
        """
        import httpx

        proxy = self.config.proxy
        if proxy:
            self._http_client = httpx.Client(
                proxy=proxy,
                verify=False,
                timeout=httpx.Timeout(30.0),
            )
            _logger.info("Rerank 服务使用代理: %s", proxy)
        else:
            self._http_client = httpx.Client(
                verify=False,
                timeout=httpx.Timeout(30.0),
            )

    def _get_rerank_url(self) -> str:
        """
        构建重排序 API 的完整 URL。

        Returns:
            str: 完整的重排序 API URL。

        Raises:
            ValueError: 当 base_url 未配置时抛出。
        """
        if not self.config.base_url:
            raise ValueError(
                "Rerank base_url 未配置。"
                "请在 rerank.base_url 中填写 DashScope 兼容 API 地址，"
                "例如 https://{workspace_id}.cn-beijing.maas.aliyuncs.com/compatible-api/v1"
            )
        base_url = self.config.base_url.rstrip("/")
        return f"{base_url}/reranks"

    def rerank(
        self,
        query: str,
        documents: list[str],
        top_n: int | None = None,
    ) -> list[dict[str, Any]]:
        """
        执行文档重排序（同步方法）。

        调用 DashScope 重排序 API，根据查询对文档列表进行相关性排序。

        Args:
            query: 用户查询文本。
            documents: 候选文档文本列表。
            top_n: 返回前 N 个最相关的文档，None 时使用配置中的值或返回全部。

        Returns:
            list[dict]: 重排序后的结果列表，每项包含 index、document、score 等字段。
                按相关性从高到低排序。

        Raises:
            ValueError: 当文档列表为空时抛出。
            requests.HTTPError: API 调用失败时抛出。
        """
        if not documents:
            raise ValueError("重排序文档列表不能为空")

        url = self._get_rerank_url()
        effective_top_n = top_n or self.config.top_n

        payload = {
            "model": self.config.model,
            "query": query,
            "documents": documents,
        }
        if effective_top_n is not None:
            payload["top_n"] = effective_top_n
        if self.config.instruct:
            payload["instruct"] = self.config.instruct

        headers = {
            "Authorization": f"Bearer {self.config.api_key}",
            "Content-Type": "application/json",
        }

        _logger.info(
            "Rerank 调用: model=%s, docs=%d, top_n=%s, instruct=%s",
            self.config.model,
            len(documents),
            effective_top_n,
            self.config.instruct,
        )

        response = self._http_client.post(
            url,
            json=payload,
            headers=headers,
        )
        response.raise_for_status()
        result = response.json()

        _logger.info("Rerank 完成: results=%d", len(result.get("results", [])))
        return result.get("results", [])

    async def arerank(
        self,
        query: str,
        documents: list[str],
        top_n: int | None = None,
    ) -> list[dict[str, Any]]:
        """
        执行文档重排序（异步方法）。

        与 rerank() 逻辑相同，但使用异步 HTTP 客户端。

        Args:
            query: 用户查询文本。
            documents: 候选文档文本列表。
            top_n: 返回前 N 个最相关的文档。

        Returns:
            list[dict]: 重排序后的结果列表。
        """
        import httpx

        url = self._get_rerank_url()
        effective_top_n = top_n or self.config.top_n

        payload = {
            "model": self.config.model,
            "query": query,
            "documents": documents,
        }
        if effective_top_n is not None:
            payload["top_n"] = effective_top_n
        if self.config.instruct:
            payload["instruct"] = self.config.instruct

        headers = {
            "Authorization": f"Bearer {self.config.api_key}",
            "Content-Type": "application/json",
        }

        async with httpx.AsyncClient(
            proxy=self.config.proxy,
            verify=False,
            timeout=httpx.Timeout(30.0),
        ) as client:
            response = await client.post(
                url,
                json=payload,
                headers=headers,
            )
            response.raise_for_status()
            result = response.json()

        _logger.info("Rerank 异步完成: results=%d", len(result.get("results", [])))
        return result.get("results", [])

    def rerank_documents(
        self,
        query: str,
        documents: list[Document],
        top_n: int | None = None,
    ) -> list[Document]:
        """
        对 LangChain Document 列表进行重排序（同步方法）。

        将 Document 列表转换为文本列表后调用 rerank API，
        再根据排序结果返回重排后的 Document 列表。

        Args:
            query: 用户查询文本。
            documents: LangChain Document 对象列表。
            top_n: 返回前 N 个最相关的文档。

        Returns:
            list[Document]: 重排序后的 Document 列表，按相关性从高到低排序。
                若重排序失败则返回原文档列表。
        """
        if not documents:
            return []

        try:
            doc_texts = [doc.page_content for doc in documents]
            results = self.rerank(query, doc_texts, top_n)

            if not results:
                _logger.warning("Rerank 返回空结果，使用原顺序")
                return documents[:top_n or len(documents)]

            reranked_docs = []
            for item in results:
                idx = item.get("index", 0)
                if 0 <= idx < len(documents):
                    doc = documents[idx]
                    # 将重排序分数写入 metadata
                    doc.metadata["rerank_score"] = item.get("relevance_score", 0)
                    reranked_docs.append(doc)

            _logger.info(
                "Rerank 文档重排序完成: input=%d, output=%d",
                len(documents),
                len(reranked_docs),
            )
            return reranked_docs

        except Exception as e:
            _logger.error("Rerank 重排序失败: %s，使用原顺序", e)
            return documents[:top_n or len(documents)]

    async def arerank_documents(
        self,
        query: str,
        documents: list[Document],
        top_n: int | None = None,
    ) -> list[Document]:
        """
        对 LangChain Document 列表进行重排序（异步方法）。

        Args:
            query: 用户查询文本。
            documents: LangChain Document 对象列表。
            top_n: 返回前 N 个最相关的文档。

        Returns:
            list[Document]: 重排序后的 Document 列表。
        """
        if not documents:
            return []

        try:
            doc_texts = [doc.page_content for doc in documents]
            results = await self.arerank(query, doc_texts, top_n)

            if not results:
                _logger.warning("Rerank 返回空结果，使用原顺序")
                return documents[:top_n or len(documents)]

            reranked_docs = []
            for item in results:
                idx = item.get("index", 0)
                if 0 <= idx < len(documents):
                    doc = documents[idx]
                    doc.metadata["rerank_score"] = item.get("relevance_score", 0)
                    reranked_docs.append(doc)

            _logger.info(
                "Rerank 文档重排序完成: input=%d, output=%d",
                len(documents),
                len(reranked_docs),
            )
            return reranked_docs

        except Exception as e:
            _logger.error("Rerank 重排序失败: %s，使用原顺序", e)
            return documents[:top_n or len(documents)]

    def close(self):
        """
        关闭同步 HTTP 客户端连接。

        在应用关闭时调用，确保资源释放。
        """
        if self._http_client:
            self._http_client.close()
            _logger.info("Rerank HTTP 客户端已关闭")


def create_rerank_service(config: RerankConfig) -> DashScopeRerankService | None:
    """
    工厂函数：根据配置创建重排序服务实例。

    当 rerank.enable 为 False 时返回 None，表示不启用重排序。

    Args:
        config: RerankConfig 配置对象。

    Returns:
        DashScopeRerankService | None: 重排序服务实例，未启用时返回 None。
    """
    if not config.enable:
        _logger.info("Rerank 服务未启用（enable=False）")
        return None

    if not config.api_key:
        raise ValueError("Rerank 服务已启用但 api_key 未配置")

    _logger.info("创建 Rerank 服务: model=%s, base_url=%s", config.model, config.base_url)
    return DashScopeRerankService(config)
