"""
Milvus 向量数据库文档加载脚本。

功能：
    - 从配置文件读取嵌入模型参数
    - 支持加载单个文件或整个目录（递归）
    - 支持多种文档格式：Markdown、PDF、TXT、DOCX
    - 文档自动切分（chunk_size=500, chunk_overlap=100）
    - 分批插入向量数据库（每批20个，适配API限制）
    - 支持测试检索验证

使用方法：
    # 查看帮助
    python load_doc_to_milvus.py --help

    # 加载单个文档
    python load_doc_to_milvus.py --docs ./气象预警功能文档.md

    # 加载目录下所有文档（递归遍历）
    python load_doc_to_milvus.py --docs ./docs/

    # 加载多个目录或文件
    python load_doc_to_milvus.py --docs ./docs/ ./knowledge/ ./readme.md

    # 重建集合（删除现有数据后重新导入）
    python load_doc_to_milvus.py --docs ./docs/ --recreate

    # 加载文档并执行测试检索
    python load_doc_to_milvus.py --docs ./docs/ --test --query "天气预警"

参数说明：
    --docs          必填，文档路径，支持多个文件或目录
    --recreate      可选，是否重建集合（删除现有数据）
    --test          可选，是否执行测试检索
    --query         可选，测试检索的查询词，默认"气象预警"

依赖环境：
    1. 激活 conda 环境: conda activate iotagent
    2. 切换到 app 目录: cd e:\\PythonProject\\IoTAgent\app
    3. 确保嵌入模型服务运行中（Ollama/DashScope/OpenAI）

支持格式：
    .md     Markdown 文件（UnstructuredMarkdownLoader）
    .pdf    PDF 文件（PyPDFLoader）
    .txt    文本文件（TextLoader）
    .docx   Word 文档（Docx2txtLoader）

配置文件：
    读取 app/core/config/yaml/development.yaml 中的配置：
    - embedding: 嵌入模型配置（provider, model_name, base_url, api_key）
    - Milvus: 向量数据库配置（MILVUS_URI 或 MILVUS_HOST/MILVUS_PORT）

Milvus 连接模式：
    1. 本地文件模式（默认）：配置 MILVUS_URI 指向本地数据库文件
    2. 远程服务模式：注释掉 MILVUS_URI，使用 MILVUS_HOST 和 MILVUS_PORT
"""

import argparse
import os
import sys
from typing import List, Iterator

from langchain_community.document_loaders import UnstructuredMarkdownLoader
from langchain_core.documents import Document

# 将项目根目录（app/ 的父目录）加入 sys.path，使 "from app.xxx" 全路径导入生效
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

class SemanticMarkdownLoader(UnstructuredMarkdownLoader):
    """
    基于 Markdown 标题结构生成语义 Document

    Element:
        Title
        NarrativeText
        Table
        ListItem
        ...
    聚合为:
        Document
        {
            page_content:
                标题 + 正文,

            metadata:
                source
                headers
        }
    """


    def lazy_load(self) -> Iterator[Document]:
        """
        LangChain Loader入口
        """
        yield from self.elements_to_documents()



    def elements_to_documents(self) -> Iterator[Document]:
        """
        Element -> Document
        """
        has_body_content = False
        elements = self._get_elements()
        base_metadata = self._get_metadata()
        # 当前标题路径
        headers = {}
        # 当前章节内容
        current_content = []
        def emit_document():
            """
            输出当前章节Document
            """
            if not current_content:
                return None
            metadata = base_metadata.copy()
            # 使用字符串而非 list，避免 langchain_milvus 推断为 DataType.ARRAY
            # 触发库内部 metadata_schema 为 None 时的下标错误
            metadata["headers"] = "\n".join(headers.values())
            return Document(
                page_content="\n\n".join(
                    current_content
                ),
                metadata=metadata
            )

        for element in elements:
            category = getattr(
                element,
                "category",
                ""
            )
            text = str(element).strip()
            if not text:
                continue
            # -------------------------
            # 标题
            # -------------------------

            if category == "Title":
                if has_body_content:
                    # 先输出上一章节
                    doc = emit_document()
                    if doc:
                        yield doc
                # 清空正文
                current_content = []
                # 获取标题层级
                depth = getattr(
                    element.metadata,
                    "category_depth",
                    1
                )
                # 更新标题
                headers[depth] = text
                # 删除更深层标题
                for level in list(headers.keys()):
                    if level > depth:
                        del headers[level]
                # 标题加入正文
                current_content.append(
                    text
                )
                has_body_content = False
            else:
                # 普通元素
                current_content.append(
                    text
                )
                has_body_content = True

        # 文件结束，输出最后一块
        doc = emit_document()
        if doc:
            yield doc

def load_settings():
    """
    加载应用配置。

    读取 app/core/config/yaml/{APP_ENV}.yaml 配置文件，默认为 development.yaml。
    包含嵌入模型配置和 Milvus 连接配置。

    Returns:
        Settings: 类型安全的配置对象
    """
    from app.core.config.settings import load_settings
    return load_settings()


def create_embedding(settings):
    """
    根据配置创建嵌入模型。

    支持多种提供方：ollama、dashscope、openai、sentence_transformers。
    具体配置从 settings.embedding 读取。

    Args:
        settings: 应用配置对象

    Returns:
        Embeddings: 嵌入模型实例
    """
    from app.core.container.rag_container import create_embedding
    return create_embedding(settings)


def load_documents(doc_paths: List[str]) -> List:
    """
    加载文档列表并切分。

    处理流程：
    1. 遍历输入路径（文件或目录）
    2. 根据文件扩展名选择对应的 Loader 加载文档
    3. 使用 RecursiveCharacterTextSplitter 切分文档
    4. 为每个切分块添加 chunk_id 和 source 元数据

    支持的格式：
    - Markdown (.md): UnstructuredMarkdownLoader
    - PDF (.pdf): PyPDFLoader
    - TXT (.txt): TextLoader
    - DOCX (.docx): Docx2txtLoader
    - 目录：递归加载所有支持格式的文件

    Args:
        doc_paths: 文档路径列表，可以是文件或目录

    Returns:
        List[Document]: 切分后的文档列表
    """
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    all_documents = []

    def load_file(file_path: str):
        """
        加载单个文件。

        根据文件扩展名选择对应的 Loader，加载失败时打印错误并返回空列表。

        Args:
            file_path: 文件路径

        Returns:
            List[Document]: 加载的文档列表，加载失败返回空列表
        """
        ext = os.path.splitext(file_path)[1].lower()

        if ext == ".md":
            from langchain_community.document_loaders import UnstructuredMarkdownLoader
            loader = SemanticMarkdownLoader(file_path)
        elif ext == ".pdf":
            from langchain_community.document_loaders import PyPDFLoader
            loader = PyPDFLoader(file_path)
        elif ext == ".txt":
            from langchain_community.document_loaders import TextLoader
            loader = TextLoader(file_path, encoding="utf-8")
        elif ext == ".docx":
            from langchain_community.document_loaders import Docx2txtLoader
            loader = Docx2txtLoader(file_path)
        else:
            print(f"[WARN] 不支持的文件格式: {file_path}")
            return []

        try:
            docs = loader.load()
            print(f"[INFO] 加载文件: {file_path}, 文档数: {len(docs)}")
            return docs
        except Exception as e:
            print(f"[ERROR] 加载文件失败: {file_path}, 错误: {e}")
            return []

    for path in doc_paths:
        if os.path.isfile(path):
            all_documents.extend(load_file(path))
        elif os.path.isdir(path):
            print(f"[INFO] 遍历目录: {path}")
            for root, dirs, files in os.walk(path):
                for file in files:
                    file_path = os.path.join(root, file)
                    all_documents.extend(load_file(file_path))
        else:
            print(f"[WARN] 路径不存在: {path}")

    if not all_documents:
        print("[WARN] 未加载到任何文档")
        return []

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=500,
        chunk_overlap=100,
        length_function=len,
    )

    split_documents = splitter.split_documents(all_documents)
    print(f"[INFO] 文档切分完成，原始文档数: {len(all_documents)}, 切分后块数: {len(split_documents)}")

    for i, doc in enumerate(split_documents):
        doc.metadata["chunk_id"] = i
        doc.metadata["source"] = doc.metadata.get("source", "")

    return split_documents


def create_milvus_store(settings, embedding, recreate: bool = False, collection_name: str | None = None):
    """
    创建 Milvus 向量存储。

    支持两种连接模式：
    1. 本地文件模式（Milvus Lite）：通过 MILVUS_URI 配置
    2. 远程服务模式：通过 MILVUS_HOST 和 MILVUS_PORT 连接

    Args:
        settings: 配置对象
        embedding: 嵌入模型
        recreate: 是否重建集合（删除现有数据）
        collection_name: 集合名称。为 None 时使用第一个配置的集合。

    Returns:
        Milvus: Milvus 向量存储实例
    """
    from langchain_milvus import Milvus

    if collection_name is None:
        collection_name = settings.get_milvus_collection_names()[0]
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

    vector_store = Milvus(
        embedding_function=embedding,
        connection_args=connection_args,
        collection_name=collection_name,
        index_params={"index_type": "FLAT", "metric_type": "L2"},
        drop_old=recreate,
    )

    if not recreate:
        try:
            # 新版 pymilvus 已移除 MilvusClient.count()，改用 get_collection_stats()
            stats = vector_store.client.get_collection_stats(collection_name=collection_name)
            count = stats.get("row_count", 0)
            print(f"[INFO] 现有向量数量: {count}")
        except Exception as e:
            print(f"[INFO] 集合不存在或无法查询数量: {e}")

    return vector_store


def add_documents_to_store(vector_store, documents: List, batch_size: int = 20):
    """
    将文档添加到向量存储。

    处理流程：
    1. 计算总批次数
    2. 分批调用 add_documents 插入向量数据库
    3. 每批完成后打印进度
    4. 全部完成后查询向量总数

    分批插入的原因：
    - DashScope API 限制每批最多 20 个文档
    - 避免一次性请求过大导致超时或失败

    Args:
        vector_store: Milvus 向量存储实例
        documents: 文档列表
        batch_size: 每批插入的文档数量，默认 20（DashScope API 限制）
    """
    if not documents:
        print("[WARN] 没有文档要添加")
        return

    print(f"[INFO] 开始添加 {len(documents)} 个文档块到向量数据库...")
    print(f"[INFO] 分批插入，每批 {batch_size} 个文档")

    total_added = 0
    total_batches = (len(documents) + batch_size - 1) // batch_size

    try:
        for i in range(total_batches):
            start = i * batch_size
            end = min((i + 1) * batch_size, len(documents))
            batch = documents[start:end]

            print(f"[INFO] 正在插入第 {i + 1}/{total_batches} 批，文档数: {len(batch)}")
            ids = vector_store.add_documents(batch)
            total_added += len(ids)

            print(f"[INFO] 第 {i + 1} 批插入完成，累计已添加: {total_added}/{len(documents)}")

        print(f"[INFO] 成功添加 {total_added} 个文档块")

        try:
            stats = vector_store.client.get_collection_stats(collection_name=vector_store.collection_name)
            count = stats.get("row_count", 0)
            print(f"[INFO] 当前向量总数: {count}")
        except Exception as e:
            print(f"[WARN] 无法查询向量总数: {e}")

    except Exception as e:
        print(f"[ERROR] 添加文档失败（第 {i + 1} 批）: {e}")
        raise


def test_search(vector_store, query: str = "气象预警"):
    """
    测试检索功能。

    使用 similarity_search 方法检索与查询词最相似的文档，
    打印前 3 条结果的内容和元数据，用于验证文档是否正确入库。

    Args:
        vector_store: Milvus 向量存储实例
        query: 测试查询词，默认"气象预警"
    """
    print(f"\n[INFO] 测试检索: {query}")

    try:
        results = vector_store.similarity_search(query, k=3)
        print(f"[INFO] 检索到 {len(results)} 条结果:")
        for i, doc in enumerate(results):
            print(f"\n[{i+1}] {doc.page_content[:200]}...")
            if doc.metadata:
                print(f"      元数据: {doc.metadata}")
    except Exception as e:
        print(f"[ERROR] 检索失败: {e}")


def main():
    """
    主函数。

    执行流程：
    1. 解析命令行参数
    2. 加载配置
    3. 创建嵌入模型
    4. 创建 Milvus 向量存储（根据配置选择本地或远程模式）
    5. 加载文档（支持文件和目录）
    6. 将文档添加到向量存储（分批插入）
    7. 可选：执行测试检索验证
    """
    parser = argparse.ArgumentParser(description="Milvus 文档加载工具")
    parser.add_argument(
        "--docs",
        nargs="+",
        required=True,
        help="文档路径，可以是文件或目录，支持 .md, .pdf, .txt, .docx 格式"
    )
    parser.add_argument(
        "--recreate",
        action="store_true",
        help="是否重建集合（删除现有数据后重新导入）"
    )
    parser.add_argument(
        "--collection",
        default=None,
        help="目标集合名称（MILVUS_COLLECTION_NAME 配置中的某个集合）。默认为第一个配置的集合。"
    )
    parser.add_argument(
        "--test",
        action="store_true",
        help="是否执行测试检索"
    )
    parser.add_argument(
        "--query",
        default="气象预警",
        help="测试检索的查询词"
    )

    args = parser.parse_args()

    print("[INFO] 加载配置...")
    settings = load_settings()

    collection_names = settings.get_milvus_collection_names()
    print(f"[INFO] 嵌入模型: {settings.embedding.provider} - {settings.embedding.model_name}")
    print(f"[INFO] 已配置 Milvus 集合: {collection_names}")

    # 确定目标集合
    target_collection = args.collection or collection_names[0]
    if target_collection not in collection_names:
        print(f"[警告] 集合 '{target_collection}' 未在 MILVUS_COLLECTION_NAME 中配置，可用集合: {collection_names}")
    print(f"[INFO] 目标集合: {target_collection}")

    print("[INFO] 创建嵌入模型...")
    embedding = create_embedding(settings)

    print("[INFO] 创建 Milvus 向量存储...")
    vector_store = create_milvus_store(settings, embedding, args.recreate, target_collection)

    print("[INFO] 加载文档...")
    documents = load_documents(args.docs)

    if documents:
        add_documents_to_store(vector_store, documents)

    if args.test and documents:
        test_search(vector_store, args.query)

    print("[INFO] 完成!")


if __name__ == "__main__":
    main()