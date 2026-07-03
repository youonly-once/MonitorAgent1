from fastapi import FastAPI
from app.api.agent_api import router as agent_router

app = FastAPI(title="Monitor Agent")

app.include_router(agent_router)