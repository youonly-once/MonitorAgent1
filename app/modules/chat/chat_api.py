"""
Chat 相关 API 路由模块。

仅提供对话相关的接口：单次对话、流式对话、中断恢复。
会话管理（列表、历史、删除）已移至 modules/thread/thread_api.py。

所有端点均通过 dependency_injector 注入 ChatService / ThreadService 实例，
并通过 get_current_user 依赖进行身份认证。

通过 BaseRequest + get_request 机制封装通用字段（如 current_user），
业务请求类只需继承 BaseRequest 即可自动获得通用字段注入。
"""

import threading

from dependency_injector.wiring import inject, Provide
from fastapi import APIRouter, Depends, HTTPException
from langchain_core.messages import HumanMessage
from langgraph.types import Command

from core.container.app_container import AppContainer
from modules.auth.auth_models import User
from modules.auth.dependencies import get_current_user
from modules.chat.chat_service import ChatService
from modules.chat.schemas import ChatRequest, ResumeRequest
from modules.thread.thread_service import ThreadService

router = APIRouter(
    prefix="/agent",
    tags=["Agent"],
)


@router.post("/chat", response_model=list | str)
@inject
async def chat(
    req: ChatRequest,
    current_user: User = Depends(get_current_user),
    chat_service: ChatService = Depends(
        Provide[AppContainer.chat_container.chat_service]
    ),
    thread_service: ThreadService = Depends(
        Provide[AppContainer.thread_container.thread_service]
    ),
):
    """
    单次对话接口。

    Args:
        req: 聊天请求体，包含 msg、thread_id、model_name。
        current_user: 当前登录用户（由鉴权依赖注入）。
        chat_service: ChatService 实例。
        thread_service: ThreadService 实例（用于 thread_id 属主校验）。

    Returns:
        list | str: 中断信息列表或 LLM 文本回复。
    """
    print(threading.current_thread())
    tid = req.thread_id or current_user.id
    if req.thread_id:
        thread = await thread_service.get_thread(req.thread_id, current_user.id)
        if not thread:
            raise HTTPException(status_code=403, detail="无权访问该会话或会话不存在")
    result = await chat_service.agent_invoke(tid, HumanMessage(content=req.msg), req.model_name)
    if "__interrupt__" in result:
        return (result["__interrupt__"][-1]).value["tool"]
    return result["messages"][-1].content


@router.post("/chat-stream")
@inject
async def chat_stream(
    req: ChatRequest,
    current_user: User = Depends(get_current_user),
    chat_service: ChatService = Depends(
        Provide[AppContainer.chat_container.chat_service]
    ),
    thread_service: ThreadService = Depends(
        Provide[AppContainer.thread_container.thread_service]
    ),
):
    """
    流式对话接口（POST 版本）。

    支持 ChatGPT 式惰性会话创建：thread_id 留空时由后端生成新会话，
    流结束后通过 `event: thread_created` 事件回传给前端。

    使用 BaseRequest + get_request 机制，current_user 自动注入到 req 中。

    Args:
        req: ChatRequest 请求体，已自动注入 current_user。
        chat_service: ChatService 实例。
        thread_service: ThreadService 实例（用于 thread_id 属主校验）。

    Returns:
        StreamingResponse: SSE 流式响应。
    """
    print(threading.current_thread())
    if req.thread_id:
        thread = await thread_service.get_thread(req.thread_id, current_user.id)
        if not thread:
            raise HTTPException(status_code=403, detail="无权访问该会话或会话不存在")
    return await chat_service.agent_stream_messages(
        current_user.id,
        req.msg,
        req.thread_id,
        req.model_name
    )


@router.post("/resume")
@inject
async def resume(
    req: ResumeRequest,
    current_user: User = Depends(get_current_user),
    chat_service: ChatService = Depends(
        Provide[AppContainer.chat_container.chat_service]
    ),
    thread_service: ThreadService = Depends(
        Provide[AppContainer.thread_container.thread_service]
    ),
):
    """
    恢复被中断的 Agent 流程（批量审批）。

    Args:
        req: 恢复请求体，包含 thread_id 和 approved_indices（被批准工具的索引列表）。
        current_user: 当前登录用户。
        chat_service: ChatService 实例。
        thread_service: ThreadService 实例（用于权限校验）。

    Returns:
        StreamingResponse: SSE 流式响应。
    """
    thread = await thread_service.get_thread(req.thread_id, current_user.id)
    if not thread:
        raise HTTPException(status_code=403, detail="无权访问该会话或会话不存在")

    config = {
        "configurable": {
            "thread_id": req.thread_id
        }
    }
    result = chat_service.graph.astream(
        Command(resume={"approved_indices": req.approved_indices}),
        config,
        stream_mode=["messages", "custom"], subgraphs=True
    )
    return await chat_service.agent_stream_output(result, req.thread_id)


@router.get("/models")
@inject
async def get_available_models(
    current_user: User = Depends(get_current_user),
    settings=Depends(Provide[AppContainer.config_container.settings]),
):
    """
    获取当前可用的模型列表。

    返回配置文件中定义的所有模型及其基本信息，供前端展示模型选择下拉框。

    Args:
        current_user: 当前登录用户。
        settings: 应用配置实例。

    Returns:
        dict: 包含 models 列表和 default_model 字段。
            models: 模型列表，每项包含 id（配置键）、name（模型名）、provider、
                base_url、temperature、max_tokens 等信息。
            default_model: 默认模型的 ID。
    """
    models = []
    default_model = settings.llms.get("default_llm", "")
    for model_key, llm_config in settings.llms.items():
        if model_key == "default_llm":
            continue
        if isinstance(llm_config, str):
            continue
        models.append({
            "id": model_key,
            "name": llm_config.model,
            "provider": llm_config.provider,
            "base_url": llm_config.base_url,
            "temperature": llm_config.temperature,
            "max_tokens": llm_config.max_tokens,
            "streaming": llm_config.streaming,
        })
    return {"models": models, "default_model": default_model}
