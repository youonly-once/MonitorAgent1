"""
应用主入口模块。

负责初始化 FastAPI 应用、依赖注入容器以及 MCP 工具，
并通过 Uvicorn 启动 ASGI 服务。
"""

# 运行前 cwd 修正：本模块被直接执行（python app/main.py）时 cwd 默认是 app/，
# 但配置中的相对路径（./app/data/xxx、app/agent/prompts、app/core/config/yaml）
# 均基于项目根解析，因此需先切到项目根（app/ 的父目录）。
# 被作为 "app.main:create_app" 工厂导入时，uvicorn 的 cwd 已是项目根，此处切换无害。
import asyncio
import logging
import os as _os
from contextlib import asynccontextmanager
from logging.handlers import RotatingFileHandler
#切换工作目录为项目根目录
_PROJECT_ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
if _os.getcwd() != _PROJECT_ROOT:
    _os.chdir(_PROJECT_ROOT)

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.container.app_container import AppContainer


# 启动前创建 container
_app_container = AppContainer()
_settings = _app_container.config_container.settings()


_logger = logging.getLogger(__name__)

class _AsyncLogFilter(logging.Filter):
    """
    日志过滤器：为每条日志记录注入 asyncio 协程信息。

    在 asyncio 事件循环中运行时，自动附加当前协程的 task_id 与 task_name；
    在同步上下文（如启动阶段、后台线程）中则标记为 "sync"，保证日志格式统一。
    """

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            task = asyncio.current_task()
            if task is not None:
                record.task_id = id(task)
                coro = task.get_coro()
                if coro is not None and hasattr(coro, '__qualname__'):
                    record.task_name = coro.__qualname__
                elif coro is not None and hasattr(coro, '__name__'):
                    record.task_name = coro.__name__
                else:
                    record.task_name = task.get_name()
            else:
                record.task_id = "-"
                record.task_name = "sync"
        except RuntimeError:
            record.task_id = "-"
            record.task_name = "sync"
        return True


def _setup_logging(log_level: str, log_file_path: str) -> None:
    """
    配置全局日志系统。

    同时输出到控制台和滚动文件，记录关键操作日志。
    日志格式包含时间、级别、线程、协程、模块名和消息，便于排查并发问题。

    Args:
        log_level: 日志级别（DEBUG / INFO / WARNING / ERROR / CRITICAL）。
        log_file_path: 日志文件路径。
    """
    log_dir = _os.path.dirname(log_file_path)
    if log_dir:
        _os.makedirs(log_dir, exist_ok=True)

    root_logger = logging.getLogger()
    root_logger.setLevel(getattr(logging, log_level.upper(), logging.INFO))

    if root_logger.handlers:
        for h in root_logger.handlers[:]:
            root_logger.removeHandler(h)

    fmt = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(threadName)s:%(thread)d | task:%(task_name)s(%(task_id)s) | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    async_filter = _AsyncLogFilter()

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(fmt)
    console_handler.addFilter(async_filter)
    root_logger.addHandler(console_handler)

    file_handler = RotatingFileHandler(
        log_file_path,
        maxBytes=10 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setFormatter(fmt)
    file_handler.addFilter(async_filter)
    root_logger.addHandler(file_handler)

    # 接管 uvicorn 日志：禁用其独立 handler，让消息传播到 root logger 统一格式
    for logger_name in ("uvicorn", "uvicorn.error"):
        ulogger = logging.getLogger(logger_name)
        ulogger.handlers.clear()
        ulogger.propagate = True

# 初始化日志
_setup_logging(_settings.LOG_LEVEL, _settings.LOG_FILE_PATH)

@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    应用生命周期管理器。

    在启动阶段完成以下工作：
    1. Wire 依赖注入容器到指定模块；
    2. 将容器挂载到 app.state 以便在请求中访问；
    3. 初始化用户库表结构；
    4. 初始化默认管理员账号（若不存在）；
    5. 异步初始化 MCP 客户端并拉取工具列表缓存到全局。

    Args:
        app: FastAPI 应用实例。

    Yields:
        None: 控制权交还给 FastAPI，开始接收请求。
    """
    _logger.info("应用启动中……")

    # 注意：模块字符串必须与 main.py 顶部的 import 路径保持一致（app.modules.xxx，带 app. 前缀）。
    # 项目统一使用长前缀 import（from app.xxx），sys.path 只保留项目根目录，
    # 避免命名空间包在双路径下解析为不同模块对象导致 wire() 绑定失效。
    _app_container.wire(
        modules=[
            "app.modules.auth.auth_api",
            "app.modules.auth.dependencies",
            "app.modules.chat.chat_api",
            "app.modules.thread.thread_api",
        ]
    )
    app.state.container = _app_container
    _logger.info("依赖注入容器 wire 完成")

    # 初始化用户库表结构
    from app.modules.auth.auth_models import AuthBase
    auth_engine = _app_container.auth_container.engine()
    async with auth_engine.begin() as conn:
        await conn.run_sync(AuthBase.metadata.create_all)
    _logger.info("用户库表结构初始化完成")

    # 初始化默认管理员账号
    auth_service = _app_container.auth_container.auth_service()
    await auth_service.init_admin_if_needed(
        admin_username=_settings.INIT_ADMIN_USERNAME,
        admin_password=_settings.INIT_ADMIN_PASSWORD,
    )
    await auth_service.init_admin_if_needed(
        admin_username='admin1',
        admin_password='admin123',
    )
    _logger.info("默认管理员账号初始化完成")

    from app.core.container.mcp_container import initialize_mcp_auth, set_mcp_tools
    await initialize_mcp_auth(_settings)
    client = _app_container.mcp_container.mcp_client()
    # 按服务器逐个获取工具，注入 server_name 到 metadata 供分组路由使用
    all_mcp_tools = []
    for server_name in _settings.mcp_servers:
        if not _settings.mcp_servers[server_name].enable:
            continue
        server_tools = await client.get_tools(server_name=server_name)
        for tool in server_tools:
            if tool.metadata is None:
                tool.metadata = {}
            tool.metadata["server_name"] = server_name
        all_mcp_tools.extend(server_tools)
        _logger.info("MCP 服务器 '%s' 加载了 %d 个工具", server_name, len(server_tools))
    set_mcp_tools(all_mcp_tools)
    _logger.info("MCP 工具初始化完成，共 %d 个工具", len(all_mcp_tools))

    _logger.info("应用启动完成")
    yield
    _logger.info("应用关闭中……")

###TODO 识别意图时，第二次发送消息可能不是全貌 意图识别会失效导致没有带工具（例如用户第一次问：帮我更新气象预警信息，AI：确定吗？ 用户：确定（此时意图识别就失败，就不会带工具调用模型了））
def create_app() -> FastAPI:
    """
    工厂函数，创建并配置 FastAPI 应用实例。

    Returns:
        FastAPI: 配置完毕的 FastAPI 应用实例。
    """
    _logger.info("创建 FastAPI 应用实例……")
    app = FastAPI(
        title="Monitor Agent",
        version="1.0.0",
        debug=_settings.LOG_LEVEL == "DEBUG",
        lifespan=lifespan,
    )
    from app.modules.chat.chat_api import router as chat_router
    from app.modules.auth.auth_api import router as auth_router
    from app.modules.thread.thread_api import router as thread_router
    app.include_router(auth_router)
    app.include_router(chat_router)
    app.include_router(thread_router)

    # 配置 CORS，允许前端跨域访问
    # 生产环境建议改为具体的域名，如 ["https://your-domain.com"]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    _logger.info("FastAPI 应用实例创建完成")
    return app



if __name__ == "__main__":
    uvicorn.run(
        "app.main:create_app",
        host=_settings.API_HOST,
        port=_settings.API_PORT,
        reload=False,
        factory=True,
        access_log=False,
        log_config=None,
    )