"""
应用主入口模块。

负责初始化 FastAPI 应用、依赖注入容器以及 MCP 工具，
并通过 Uvicorn 启动 ASGI 服务。
"""

from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI


from core.container.app_container import AppContainer

# 启动前创建 container
app_container = AppContainer()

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
    app_container.wire(
        modules=[
            "app.api.agent_api",
            "app.api.auth_api",
            "app.auth.dependencies",
        ]
    )
    app.state.container = app_container

    settings = app_container.config_container.settings()

    # 初始化用户库表结构
    from auth.models import AuthBase
    auth_engine = app_container.auth_container.engine()
    async with auth_engine.begin() as conn:
        await conn.run_sync(AuthBase.metadata.create_all)

    # 初始化默认管理员账号
    auth_service = app_container.auth_container.auth_service()
    await auth_service.init_admin_if_needed(
        admin_username=settings.INIT_ADMIN_USERNAME,
        admin_password=settings.INIT_ADMIN_PASSWORD,
    )

    from core.container.mcp_container import initialize_mcp_auth, set_mcp_tools
    await initialize_mcp_auth(settings)

    client = app_container.mcp_container.mcp_client()
    tools = await client.get_tools()
    set_mcp_tools(tools)

    yield


def create_app() -> FastAPI:
    """
    工厂函数，创建并配置 FastAPI 应用实例。

    Returns:
        FastAPI: 配置完毕的 FastAPI 应用实例。
    """
    settings = app_container.config_container.settings()
    app = FastAPI(
        title="Monitor Agent",
        version="1.0.0",
        debug=settings.LOG_LEVEL == "DEBUG",
        lifespan=lifespan,
    )
    from app.api.agent_api import router as agent_router
    from app.api.auth_api import router as auth_router
    app.include_router(auth_router)
    app.include_router(agent_router)
    return app



if __name__ == "__main__":
    settings = app_container.config_container.settings()
    uvicorn.run(
        "app.main:create_app",
        host=settings.API_HOST,
        port=settings.API_PORT,
        reload=False,
        factory=True,
    )