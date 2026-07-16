from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI

from app.api.agent_api import router as agent_router
from app.config.settings import settings

from core.container.db_container import container


@asynccontextmanager
async def lifespan(app: FastAPI):
    await container.async_startup()
    yield
    await container.async_shutdown()


def create_app() -> FastAPI:
    app = FastAPI(
        title="Monitor Agent",
        version="1.0.0",
        debug=settings.LOG_LEVEL == "DEBUG",
        lifespan=lifespan,
    )

    app.include_router(agent_router)
    return app



if __name__ == "__main__":
    uvicorn.run(
        "app.main:create_app",
        host=settings.API_HOST,
        port=settings.API_PORT,
        reload=settings.LOG_LEVEL == "DEBUG",
        factory=True,
    )