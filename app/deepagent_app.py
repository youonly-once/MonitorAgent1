"""
DeepAgent 应用模块（基于 deepagents 库）。

使用 deepagents.create_deep_agent 通过参数传递即可获得一个具备
自动工具调用、子 agent 委派、上下文自动压缩、文件系统工具、长 horizon
任务支持等能力的完整深度 Agent，无需手动构造 LangGraph 图。

create_deep_agent 内部自动装配：
    - SummarizationMiddleware：上下文自动压缩（对应 event_agent 的压缩能力）
    - SubAgentMiddleware：通过 task 工具委派子 agent（对应子 agent 能力）
    - FilesystemMiddleware：内置 ls/read_file/write_file/edit_file/glob/grep 工具
    - 高递归上限（9999）：支持多步推理

本模块完全复用项目现有配置，不修改任何已有文件，与 event_agent 并存：
    - LLM：load_settings + build_chat_model（与 deepagent_demo.py 一致）
    - Checkpointer：create_checkpointer（sqlite，复用 dev.db）
    - 本地工具：weather.py + common.py（10 个工具）
    - MCP 工具：可选加载（无启用的 MCP 服务器时跳过）
    - RAG 工具：可选加载（向量库初始化失败时跳过）
    - 提示词引擎：load_prompt_template_engine

运行方式（需在 app/ 目录下执行）：
    python deepagent_app.py

对外提供可复用函数：
    build_deep_agent_graph(settings, checkpointer, print_progress)
    供 deep_agent.py（LangGraph Studio 入口）复用，避免重复构建逻辑。
"""

import asyncio
import sys
from typing import TYPE_CHECKING, Optional

from deepagents import SubAgent, create_deep_agent
from langchain_core.messages import AIMessageChunk, HumanMessage, ToolMessage

from app.agent.prompts.engine import load_prompt_template_engine
from app.agent.tools.common import get_common_tools
from app.agent.tools.rag_search import create_rag_tool
from app.agent.tools.weather import get_humidity, get_temperature
from app.core.config.settings import LLMConfig, Settings, load_settings
from app.core.container.mcp_container import create_mcp_client, initialize_mcp_auth
from app.core.container.rag_container import (
    create_chroma_store,
    create_embedding,
    create_milvus_stores,
)
from app.core.llm.llm_factory import build_chat_model
from app.core.rag.rerank_service import create_rerank_service as _create_rerank
from app.db.checkpointer import create_checkpointer
from deepagents.backends.filesystem import FilesystemBackend

if TYPE_CHECKING:
    # 仅用于类型注解，避免运行时不必要的导入与潜在循环依赖
    from langgraph.graph.state import CompiledStateGraph


# 任务规划引导文本：让模型借助内置文件系统工具维护 TODO 清单，
# 等价于早期版本 TodoListMiddleware 提供的 write_todos / read_todos 能力。
_TASK_PLANNING_SUFFIX = """

## 任务规划指引（复杂任务必读）

对于需要多步骤、多工具协作的复杂任务，必须按以下流程执行：

1. **建立清单**：先用 `write_file` 创建 `TODO.md`，把任务拆解为可验证的待办项，
   每项以 `- [ ]` 开头，例如：
   ```
   - [ ] 查询北京今日温度
   - [ ] 查询北京今日湿度
   - [ ] 综合数据给出天气建议
   ```

2. **逐步执行**：每完成一项，立即用 `edit_file` 将对应行的 `- [ ]` 改为 `- [x]`，
   保持清单与实际进度同步。

3. **委派子任务**：对于需要深入检索或独立推理的子任务，使用 `task` 工具
   委派给 `researcher` 子 agent，避免主上下文被大量中间结果淹没。

4. **进度汇报**：每个关键步骤后，向用户输出一句话简短进度
   （如"已完成温度查询，正在查询湿度..."）。

5. **完成复核**：全部完成后，用 `read_file` 读取 `TODO.md` 复核是否有遗漏项，
   确认所有项均为 `- [x]` 后再给出最终回答。

简单问题（单一工具调用即可解答的）无需走此流程，直接调用工具回答即可。
"""


def _load_system_prompt(prompt_engine, settings) -> str:
    """
    加载系统提示词，按优先级回退，并追加任务规划引导。

    优先级：system/main.txt → system/main-B.txt → 内置默认提示词。
    所有分支末尾均追加 _TASK_PLANNING_SUFFIX，引导模型使用文件系统工具
    维护 TODO 清单（等价于早期版本 TodoListMiddleware 的能力）。

    Args:
        prompt_engine: 提示词模板引擎实例。
        settings: 应用配置对象，用于读取 AGENT_NAME。

    Returns:
        str: 渲染后的系统提示词文本（含任务规划引导）。
    """
    agent_name = getattr(settings, "AGENT_NAME", "IoT Agent")
    base_prompt = None
    # 依次尝试 main.txt 与 main-B.txt
    for template_name in ("system/main.txt"):
        try:
            prompt = prompt_engine.render(
                template_name, {"agent_name": agent_name}
            )
            if prompt and prompt.strip():
                base_prompt = prompt
                break
        except Exception:
            continue
    # 内置默认提示词（所有模板均加载失败时使用）
    if base_prompt is None:
        base_prompt = (
            f"你是 {agent_name}，一个具备工具调用能力的智能助手。\n"
            "请根据用户问题，主动调用可用工具获取信息，并结合工具返回结果"
            "给出准确、简洁的回答。\n"
            "如果工具调用失败或无法解决问题，请如实告知用户并给出可行建议。"
        )
    # 追加任务规划引导，启用基于文件系统工具的 TODO 管理能力
    return base_prompt + _TASK_PLANNING_SUFFIX


def _resolve_default_llm_config(settings) -> tuple[str, LLMConfig]:
    """
    从多模型配置中解析默认模型的标识与配置对象。

    Args:
        settings: 应用配置对象，需包含 llms 字典。

    Returns:
        tuple: (模型标识, LLMConfig 配置对象)。

    Raises:
        SystemExit: 当未配置任何可用模型时退出。
    """
    llms_cfg = settings.llms or {}
    default_key = llms_cfg.get("default_llm")
    if not default_key:
        print("未配置 default_llm，请检查 development.yaml")
        sys.exit(1)
    llm_config = llms_cfg.get(default_key)
    if not isinstance(llm_config, LLMConfig):
        print(f"默认模型 '{default_key}' 配置无效，请检查 development.yaml")
        sys.exit(1)
    return default_key, llm_config


def _collect_local_tools() -> list:
    """
    收集本地可用工具列表。

    Returns:
        list: 本地工具对象列表（天气查询 + 通用工具）。
    """
    return [get_temperature, get_humidity, *get_common_tools()]


async def _collect_mcp_tools(settings) -> list:
    """
    异步获取 MCP 工具列表。

    与 main.py / langgraph_api.py 中的初始化逻辑一致：
    先执行 MCP 登录获取 token，再通过 client.get_tools() 拉取工具列表。

    Args:
        settings: 应用配置对象，含 mcp_servers 字典。

    Returns:
        list: MCP 工具对象列表；无启用的服务器时返回空列表。
    """
    enabled = [
        name for name, s in (settings.mcp_servers or {}).items() if s.enable
    ]
    if not enabled:
        return []
    await initialize_mcp_auth(settings)
    client = create_mcp_client(settings)
    return await client.get_tools()


def _collect_rag_tool(settings) -> list:
    """
    创建 RAG 检索工具。

    根据 VECTOR_STORE_TYPE 动态选择 Milvus 或 Chroma 向量库。
    当 MILVUS_COLLECTION_NAME 配置多个集合时，每个集合创建独立的 RAG 工具。
    支持可选的重排序（Rerank）服务。

    Args:
        settings: 应用配置对象，包含向量库连接参数。

    Returns:
        list: RAG 工具列表；初始化失败或无向量库时返回空列表。
    """
    try:
        embedding = create_embedding(settings)
        rerank_service = _create_rerank(settings.rerank)
        vs_type = getattr(settings, "VECTOR_STORE_TYPE", "milvus").lower()
        if vs_type == "milvus":
            milvus_stores = create_milvus_stores(settings, embedding)
            tools = []
            for name, store in milvus_stores.items():
                safe_name = name.replace("-", "_").replace(".", "_")
                tool = create_rag_tool(
                    store,
                    tool_name=f"retrieve_knowledge_from_{safe_name}",
                    description=f"从知识库 '{name}' 中检索相关信息来回答用户问题。当用户询问与 {name} 相关的话题时，使用此工具获取知识背景。",
                    rerank_service=rerank_service,
                )
                tools.append(tool)
            return tools
        elif vs_type == "chroma":
            vector_store = create_chroma_store(settings, embedding)
            return [create_rag_tool(vector_store, rerank_service=rerank_service)] if vector_store else []
        else:
            print(f"[警告] 不支持的向量数据库类型: {vs_type}，跳过 RAG 工具")
            return []
    except Exception as e:
        print(f"[警告] RAG 工具初始化失败，跳过：{e}")
        return []


def _build_subagents(model) -> list[SubAgent]:
    """
    构建子 agent 列表，用于主 agent 委派复杂子任务。

    子 agent 通过内置的 task 工具被调用，具备独立的上下文窗口，
    适合执行需要多步检索或独立推理的子任务。

    Args:
        model: 主 agent 使用的 LLM 实例，子 agent 默认复用同一模型。

    Returns:
        list[SubAgent]: 子 agent 规格列表。
    """
    # SubAgent 是 TypedDict，使用字典字面量构造
    researcher: SubAgent = {
        "name": "researcher",
        "description": (
            "负责检索知识库和查询历史信息的研究子 agent。"
            "适合需要深入查询、多步检索或整理结构化研究结论的任务，"
            "例如：综合多个文档回答复杂业务问题、汇总历史预警数据等。"
        ),
        "system_prompt": (
            "你是一个研究型子 agent，擅长通过 RAG 检索工具和查询工具"
            "获取知识库内容与历史数据，并整理成结构化、可被主 agent 直接引用"
            "的研究结论。\n"
            "要求：\n"
            "1. 优先调用 retrieve_weather_warning_knowledge 等检索工具获取信息；\n"
            "2. 返回结果需简洁、准确，避免冗余解释；\n"
            "3. 若检索不到相关信息，明确说明并给出建议。"
        ),
        "model": model,
    }
    return [researcher]


async def _stream_response(graph, user_input: str, config: dict) -> None:
    """
    流式输出 Agent 响应。

    使用 stream_mode="messages" 逐 token 输出 AI 推理内容，
    并在工具调用时打印简短的执行提示，保证交互过程可见。
    由于 deepagents 内置 task 工具调用子 agent 时也会产生 AIMessageChunk
    与 ToolMessage，本函数无需特殊处理即可正确显示子 agent 调用过程。

    Args:
        graph: 已编译的 Deep Agent 图实例。
        user_input: 用户输入文本。
        config: LangGraph 运行配置，需包含 thread_id。
    """
    printed_tool_hint = False
    async for event in graph.astream(
        {"messages": [HumanMessage(content=user_input)]},
        config=config,
        stream_mode="messages",
    ):
        # stream_mode="messages" 产出 (message_chunk, metadata) 元组
        chunk = event[0] if isinstance(event, tuple) else event

        if isinstance(chunk, AIMessageChunk):
            content = chunk.content
            if content:
                print(content, end="", flush=True)
            # 检测到工具调用意图时输出提示（仅提示一次）
            if chunk.tool_call_chunks and not printed_tool_hint:
                print("\n  [调用工具中...]", flush=True)
                printed_tool_hint = True
        elif isinstance(chunk, ToolMessage):
            # 工具执行完成，重置标记以便后续工具调用可再次提示
            print(f"\n  [工具 {chunk.name} 已返回结果]", flush=True)
            printed_tool_hint = False
    print()  # 响应结束换行


async def chat_loop(graph) -> None:
    """
    命令行交互循环，流式输出 Agent 响应。

    使用固定 thread_id 以支持多轮对话状态持久化（依赖 Checkpointer），
    deepagents 的 SummarizationMiddleware 会在长对话时自动压缩上下文。

    Args:
        graph: 已编译的 Deep Agent 图实例。
    """
    print("=" * 60)
    print("DeepAgent (deepagents) 已启动，输入 'exit' 或 'quit' 退出")
    print("提示：本 Agent 具备自动工具调用、子 agent 委派、上下文压缩能力")
    print("      内置文件系统工具（ls/read_file/glob/grep/edit_file）已挂载真实磁盘")
    print("=" * 60)

    config = {"configurable": {"thread_id": "deepagent-app"}}

    while True:
        try:
            user_input = input("\n用户: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n再见！")
            break

        if not user_input:
            continue
        if user_input.lower() in {"exit", "quit", "q"}:
            print("再见！")
            break

        print("助手: ", end="", flush=True)
        try:
            await _stream_response(graph, user_input, config)
        except Exception as e:
            print(f"\n[执行出错] {e}")


async def build_deep_agent_graph(
    settings: Optional[Settings] = None,
    checkpointer=None,
    print_progress: bool = False,
) -> "CompiledStateGraph":
    """
    构建 Deep Agent 图实例，供 CLI 与 LangGraph Studio 入口复用。

    统一封装配置加载、模型创建、工具收集、子 agent 构建、backend 创建与
    create_deep_agent 调用。CLI 与 Studio 入口仅需传入不同的 checkpointer
    策略即可复用同一份构建逻辑，避免代码重复。

    Args:
        settings: 应用配置对象；None 时调用 load_settings() 加载。
        checkpointer: Checkpointer 实例。CLI 传入自建的 sqlite checkpointer；
            LangGraph Studio 入口应传 None，由平台在运行时注入。
        print_progress: 是否在 stdout 打印工具加载进度。CLI 用 True，
            Studio 入口用 False 避免污染 langgraph CLI 输出。

    Returns:
        CompiledStateGraph: 已编译的 Deep Agent 图实例。

    Raises:
        SystemExit: 当未配置任何可用模型时（_resolve_default_llm_config 触发）。

    Note:
        - 不预绑定工具到 LLM，由 create_deep_agent 内部统一处理工具绑定；
        - create_deep_agent 内部自动装配 SummarizationMiddleware、
          SubAgentMiddleware、FilesystemMiddleware 等中间件；
        - 默认 recursion_limit=9999，支持长 horizon 多步任务。
    """
    def _log(msg: str) -> None:
        """按 print_progress 开关输出进度信息，避免污染 Studio 入口输出。"""
        if print_progress:
            print(msg)

    # 1. 加载配置
    if settings is None:
        settings = load_settings()

    # 2. 解析默认模型配置并创建 LLM 实例
    model_key, llm_config = _resolve_default_llm_config(settings)
    llm = build_chat_model(llm_config)

    # 3. 加载系统提示词
    prompt_engine = load_prompt_template_engine(settings)
    system_prompt = _load_system_prompt(prompt_engine, settings)

    # 4. 收集工具：本地 + MCP（可选）+ RAG（可选）
    tools = _collect_local_tools()
    _log(f"已加载 {len(tools)} 个本地工具：{[t.name for t in tools]}")

    mcp_tools = await _collect_mcp_tools(settings)
    if mcp_tools:
        tools.extend(mcp_tools)
        _log(f"已加载 {len(mcp_tools)} 个 MCP 工具：{[t.name for t in mcp_tools]}")
    else:
        _log("未启用 MCP 服务器或无可用 MCP 工具")

    rag_tools = _collect_rag_tool(settings)
    if rag_tools:
        tools.extend(rag_tools)
        _log(f"已加载 {len(rag_tools)} 个 RAG 工具：{[t.name for t in rag_tools]}")
    else:
        _log("未加载 RAG 工具（向量库未启用或初始化失败）")

    # 5. 构建子 agent
    subagents = _build_subagents(llm)
    _log(f"已配置 {len(subagents)} 个子 agent：{[s['name'] for s in subagents]}")

    _log(f"使用模型：{llm_config.model}（{model_key}）")
    _log("内置能力：自动工具调用 / 子 agent 委派 / 上下文自动压缩 / 文件系统工具")

    # 6. 创建文件系统后端
    #    FilesystemBackend：让内置 ls/read_file/glob/grep 等工具直接访问真实磁盘，
    #    否则默认 StateBackend 是空内存，模型看不到任何文件会转而要求用户粘贴代码。
    #    root_dir 默认为当前工作目录（app/），可通过传入绝对路径扩大访问范围。
    #    virtual_mode=False 允许绝对路径访问，便于检查项目任意目录。
    backend = FilesystemBackend(root_dir=".", virtual_mode=False)

    # 7. create_deep_agent 内部完成 model.bind_tools(tools)，
    #    并自动装配中间件栈（SummarizationMiddleware 等）
    return create_deep_agent(
        model=llm,
        tools=tools,
        #system_prompt=system_prompt,
        #subagents=subagents,
        backend=backend,
       # checkpointer=checkpointer,
    )


async def main() -> None:
    """
    DeepAgent CLI 主入口。

    使用项目自建的 sqlite checkpointer 调用 build_deep_agent_graph 构建图，
    并进入命令行交互循环。

    执行流程：
        1. 加载应用配置；
        2. 使用 create_checkpointer 创建 sqlite 持久化器；
        3. 调用 build_deep_agent_graph 构建图（启用进度打印）；
        4. 进入 chat_loop 命令行交互。
    """
    settings = load_settings()
    async with create_checkpointer(settings) as checkpointer:
        graph = await build_deep_agent_graph(
            settings=settings,
            checkpointer=checkpointer,
            print_progress=True,
        )
        await chat_loop(graph)


if __name__ == "__main__":
    asyncio.run(main())
