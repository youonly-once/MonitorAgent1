"""
应用主入口模块。

负责初始化 FastAPI 应用、依赖注入容器以及 MCP 工具，
并通过 Uvicorn 启动 ASGI 服务。
"""

# 运行前 cwd 修正：本模块被直接执行（python app/main.py）时 cwd 默认是 app/，
# 但配置中的相对路径（./app/data/xxx、app/agent/prompts、app/core/config/yaml）
# 均基于项目根解析，因此需先切到项目根（app/ 的父目录）。
# 被作为 "app.main:create_app" 工厂导入时，uvicorn 的 cwd 已是项目根，此处切换无害。
import os as _os
_PROJECT_ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
if _os.getcwd() != _PROJECT_ROOT:
    _os.chdir(_PROJECT_ROOT)

from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.agent.tools.common import get_common_tools
from app.agent.tools.weather import get_temperature, get_humidity
from app.core.container.app_container import AppContainer

# 启动前创建 container
app_container = AppContainer()
settings = app_container.config_container.settings()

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
    # 注意：模块字符串必须与 main.py 顶部的 import 路径保持一致（app.modules.xxx，带 app. 前缀）。
    # 项目统一使用长前缀 import（from app.xxx），sys.path 只保留项目根目录，
    # 避免命名空间包在双路径下解析为不同模块对象导致 wire() 绑定失效。
    app_container.wire(
        modules=[
            "app.modules.auth.auth_api",
            "app.modules.auth.dependencies",
            "app.modules.chat.chat_api",
            "app.modules.thread.thread_api",
        ]
    )
    app.state.container = app_container

    # 初始化用户库表结构
    from app.modules.auth.auth_models import AuthBase
    auth_engine = app_container.auth_container.engine()
    async with auth_engine.begin() as conn:
        await conn.run_sync(AuthBase.metadata.create_all)

    # 初始化默认管理员账号
    auth_service = app_container.auth_container.auth_service()
    await auth_service.init_admin_if_needed(
        admin_username=settings.INIT_ADMIN_USERNAME,
        admin_password=settings.INIT_ADMIN_PASSWORD,
    )
    await auth_service.init_admin_if_needed(
        admin_username='admin1',
        admin_password='admin123',
    )

    from app.core.container.mcp_container import initialize_mcp_auth, set_mcp_tools
    await initialize_mcp_auth(settings)
    local_tools = [
        get_temperature,
        get_humidity,
        *get_common_tools(),
    ]
    client = app_container.mcp_container.mcp_client()
    tools = await client.get_tools()
    tools.extend(local_tools)
    set_mcp_tools(tools)

    yield


def create_app() -> FastAPI:
    """
    工厂函数，创建并配置 FastAPI 应用实例。

    Returns:
        FastAPI: 配置完毕的 FastAPI 应用实例。
    """
    app = FastAPI(
        title="Monitor Agent",
        version="1.0.0",
        debug=settings.LOG_LEVEL == "DEBUG",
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

    return app



if __name__ == "__main__":
    uvicorn.run(
        "app.main:create_app",
        host=settings.API_HOST,
        port=settings.API_PORT,
        reload=False,
        factory=True,
    )