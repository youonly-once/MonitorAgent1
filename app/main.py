import uvicorn
from fastapi import FastAPI
from app.api.agent_api import router as agent_router



if __name__ == "__main__":
    app = FastAPI(title="Monitor Agent")

    app.include_router(agent_router)
    uvicorn.run(app, host="127.0.0.1", port=8000)