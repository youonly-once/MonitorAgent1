"""
LangGraph Platform / Studio 入口模块。

为 `langgraph dev` / `langgraph up` 提供 CompiledStateGraph 实例。
LangGraph 平台在运行时注入自身的 checkpointer，因此本模块编译图时
不传入 checkpointer（传 None），由平台负责线程持久化与状态管理。

模块被 langgraph CLI 导入时执行以下步骤：
1. 将 app/ 加入 sys.path 并切换工作目录，保证现有相对路径导入与配置加载正常；
2. 预注入 image_util mock，避免在无 IPython / 无图形界面环境下编译失败；
3. 加载 settings（YAML 配置）；
4. 异步初始化 MCP 工具（asyncio.run，导入阶段无运行中事件循环）；
5. 合并本地工具与 RAG 工具；
6. 创建多模型实例字典（已绑定工具）；
7. 创建 prompt_engine 与 retriever；
8. 调用 create_event_graph 编译图（checkpointer=None）；
9. 暴露 graph 模块级变量供 LangGraph 平台使用。
"""

import asyncio
import os
import sys
import types

# ── 1. 路径与工作目录修正 ──────────────────────────────────
# langgraph CLI 以项目根目录为 cwd，而本项目的导入路径与配置文件路径
# 均基于 app/ 目录，因此需要将 app/ 加入 sys.path 并切换 cwd。
_APP_DIR = os.path.dirname(os.path.abspath(__file__))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)
os.chdir(_APP_DIR)

# ── 2. 预注入 image_util mock ──────────────────────────────
# display_graph 依赖 IPython.display 且会生成 PNG 文件，在 LangGraph
# 容器环境中既无必要也可能因缺少依赖而失败，故替换为空操作。
# 必须在 agent.event_agent.graph 被导入之前完成注入。
_mock_image_util = types.ModuleType("utils.image_util")
_mock_image_util.display_graph = lambda *args, **kwargs: None
sys.modules["utils.image_util"] = _mock_image_util

# ── 3. 加载配置 ────────────────────────────────────────────
from core.config.settings import load_settings

settings = load_settings()

# ── 4. 异步初始化 MCP 工具 ─────────────────────────────────
from core.container.mcp_container import create_mcp_client, initialize_mcp_auth
from agent.tools.common import get_common_tools
from agent.tools.weather import get_temperature, get_humidity


async def _init_mcp_tools():
    """
    异步获取 MCP 工具列表（含登录鉴权）。

    与 main.py lifespan 中的逻辑一致：先执行 MCP 登录获取 token，
    再通过 client.get_tools() 拉取工具列表。

    Returns:
        list: MCP 工具对象列表（启用时），未启用任何服务器时返回空列表。
    """
    await initialize_mcp_auth(settings)
    client = create_mcp_client(settings)
    return await client.get_tools()


# 导入阶段无运行中事件循环，可安全使用 asyncio.run
_mcp_tools = asyncio.run(_init_mcp_tools())

# 本地工具（与 main.py lifespan 中的逻辑一致）
_local_tools = [get_temperature, get_humidity, *get_common_tools()]

# 容器中 mcp_tools 实际包含 MCP + 本地工具（main.py lifespan 通过 set_mcp_tools 缓存）
# LLM 绑定工具时使用此列表作为 mcp_tools 参数
_tools_for_llm = list(_mcp_tools)
_tools_for_llm.extend(_local_tools)

# ── 5. 创建 RAG 检索器与 RAG 工具 ──────────────────────────
from core.container.rag_container import (
    create_chroma_store,
    create_embedding,
    create_milvus_store,
    create_retriever,
)
from agent.tools.rag_search import create_rag_tool

_embedding = create_embedding(settings)
_vs_type = settings.VECTOR_STORE_TYPE
if _vs_type == "milvus":
    _vector_store = create_milvus_store(settings, _embedding)
elif _vs_type == "chroma":
    _vector_store = create_chroma_store(settings, _embedding)
else:
    raise ValueError(f"不支持的向量数据库类型: {_vs_type}")

_retriever = create_retriever(settings, _vector_store)
_rag_tools = [create_rag_tool(_vector_store)] if _vector_store else []

# 全部工具（MCP + 本地 + RAG），传给 ToolExecutorNode 执行
_all_tools = list(_tools_for_llm)
_all_tools.extend(_rag_tools)

# ── 6. 创建多模型实例与 prompt_engine ──────────────────────
from core.container.llm_container import create_llms_factory
from agent.prompts.engine import load_prompt_template_engine

_prompt_engine = load_prompt_template_engine(settings)
# LLM 绑定工具：mcp_tools=MCP+本地，extra_tools=RAG（与 app_container 一致）
_llms = create_llms_factory(settings, _tools_for_llm, extra_tools=_rag_tools)

# ── 7. 编译图（checkpointer=None，由 LangGraph 平台注入）──
from agent.event_agent.graph import create_event_graph

graph = create_event_graph(
    mcp_tools=_all_tools,
    checkpointer=None,
    prompt_engine=_prompt_engine,
    llms=_llms,
    retriever=_retriever,
    settings=settings,
)
