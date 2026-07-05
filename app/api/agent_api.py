from fastapi import APIRouter
import uvicorn
router = APIRouter(
    prefix="/agent",
    tags=["Agent"]
)


@router.post("/chat", response_model=str)
def chat():
    """
    Agent对话接口
    """
    return "hello"


@router.get("/health")
def health():
    """
    健康检查
    """
    return {"status": "ok"}