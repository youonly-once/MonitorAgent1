"""
DeepAgent 的 LangGraph Platform / Studio 入口模块。

为 `langgraph dev` / `langgraph up` 提供 CompiledStateGraph 实例。
LangGraph 平台在运行时注入自身的 checkpointer，因此本模块编译图时
不传入 checkpointer（传 None），由平台负责线程持久化与状态管理。

模块被 langgraph CLI 导入时执行以下步骤：
1. 将 app/ 加入 sys.path 并切换工作目录，保证现有相对路径导入与配置加载正常；
2. 加载 settings（YAML 配置）；
3. 调用 deepagent_app.build_deep_agent_graph(checkpointer=None) 构建图
   （内部含 MCP 工具的异步初始化，通过 asyncio.run 在导入阶段完成）；
4. 暴露 graph 模块级变量供 LangGraph 平台使用。

与 langgraph_api.py（event_agent 的 Studio 入口）模式完全一致，仅构建逻辑
来源不同（来自 deepagent_app.build_deep_agent_graph）。

启动方式（在项目根目录执行）：
    langgraph dev
然后在浏览器访问 LangSmith Studio，选择 `deep_agent` 图即可调试。
"""

import asyncio
import os
import sys

# ── 1. 路径与工作目录修正 ──────────────────────────────────
# langgraph CLI 以项目根目录为 cwd，而本项目的导入路径与配置文件路径
# 均基于 app/ 目录，因此需要将 app/ 加入 sys.path 并切换 cwd。
# 这一步必须在任何项目内模块导入之前完成，否则 from core.config.settings
# 之类的导入会失败。
_APP_DIR = os.path.dirname(os.path.abspath(__file__))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)
os.chdir(_APP_DIR)

# ── 2. 加载配置 ────────────────────────────────────────────
# 单独加载 settings，避免在 build_deep_agent_graph 内重复加载（保证两次调用
# 之间配置一致，并便于在本模块级检查配置问题）。
from core.config.settings import load_settings

settings = load_settings()

# ── 3. 构建 Deep Agent 图（checkpointer=None，由平台注入）──
# deepagent_app.build_deep_agent_graph 是 async 函数（MCP 工具加载是异步的），
# 导入阶段无运行中事件循环，可安全使用 asyncio.run。
# print_progress=False 避免污染 langgraph CLI 自身的 stdout 输出。
from deepagent_app import build_deep_agent_graph

graph = asyncio.run(
    build_deep_agent_graph(
        settings=settings,
        checkpointer=None,
        print_progress=False,
    )
)
