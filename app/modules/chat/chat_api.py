"""
Chat 相关 API 路由模块。

仅提供对话相关的接口：单次对话、流式对话、中断恢复。
会话管理（列表、历史、删除）已移至 modules/thread/thread_api.py。

所有端点均通过 dependency_injector 注入 ChatService / ThreadService 实例，
并通过 get_current_user 依赖进行身份认证。

通过 BaseRequest + get_request 机制封装通用字段（如 current_user），
业务请求类只需继承 BaseRequest 即可自动获得通用字段注入。
"""

import logging

from dependency_injector.wiring import inject, Provide
from fastapi import APIRouter, Depends, HTTPException

from app.core.container.app_container import AppContainer
from app.modules.auth.auth_models import User
from app.modules.auth.dependencies import get_current_user
from app.modules.chat.chat_service import ChatService
from app.modules.chat.schemas import ChatRequest, ResumeRequest, StopRequest
from app.modules.chat.task_manager import TaskManager
from app.modules.thread.thread_service import ThreadService

router = APIRouter(
    prefix="/agent",
    tags=["Agent"],
)

_logger = logging.getLogger(__name__)


def _resolve_custom_mode(requested: bool, user: User) -> bool:
    """
    根据用户权限解析 custom_mode 参数。

    仅管理员可以启用 custom_mode，普通用户即使传 True 也会被忽略。

    Args:
        requested: 请求中传入的 custom_mode 值。
        user: 当前登录用户。

    Returns:
        bool: 实际生效的 custom_mode 值。
    """
    if requested and user.role != "admin":
        _logger.warning("用户 %s (role=%s) 尝试启用 custom_mode，已忽略", user.username, user.role)
        return False
    return requested


@router.post("/chat_ainvoke")
@inject
async def chat_ainvoke(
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
    非流式对话接口。

    与 /chat-stream 功能相同，但一次性返回完整结果，不做 SSE 流式推送。
    适用于不需要实时输出的场景（如 API 调用、后台任务等）。

    支持 ChatGPT 式惰性会话创建：thread_id 留空时由后端生成新会话，
    并在返回结果中携带 thread 信息。

    Args:
        req: ChatRequest 请求体。
        current_user: 当前登录用户（权限校验用）。
        chat_service: ChatService 实例。
        thread_service: ThreadService 实例（用于 thread_id 属主校验）。

    Returns:
        dict: 对话结果，包含 content（AI 回复）、thread_id、interrupted 等字段。
    """
    if req.thread_id:
        thread = await thread_service.get_thread(req.thread_id, current_user.id)
        if not thread:
            raise HTTPException(status_code=403, detail="无权访问该会话或会话不存在")

    _logger.info("用户 %s 发起非流式对话：thread_id=%s, msg_len=%d",
                current_user.username, req.thread_id, len(req.msg))

    return await chat_service.chat_ainvoke(
        current_user.id,
        req.msg,
        req.thread_id,
        req.model_name,
    )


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
        current_user: 当前登录用户（权限校验用）。
        chat_service: ChatService 实例。
        thread_service: ThreadService 实例（用于 thread_id 属主校验）。

    Returns:
        StreamingResponse: SSE 流式响应。
    """
    if req.thread_id:
        thread = await thread_service.get_thread(req.thread_id, current_user.id)
        if not thread:
            raise HTTPException(status_code=403, detail="无权访问该会话或会话不存在")

    effective_custom_mode = _resolve_custom_mode(req.custom_mode, current_user)
    effective_custom_mode = True
    _logger.info("用户 %s 发起对话：thread_id=%s, custom_mode=%s (requested=%s)",
                current_user.username, req.thread_id, effective_custom_mode, req.custom_mode)

    return await chat_service.chat_astream(
        current_user.id,
        req.msg,
        req.thread_id,
        req.model_name,
        effective_custom_mode,
    )
@router.post("/chat-stop")
@inject
async def chat_stop(
    req: StopRequest,
    current_user: User = Depends(get_current_user),
    task_manager: TaskManager = Depends(
        Provide[AppContainer.chat_container.task_manager]
    ),
    thread_service: ThreadService = Depends(
        Provide[AppContainer.thread_container.thread_service]
    ),
):
    """
    手动取消指定会话的当前流式任务。

    Args:
        req: 停止请求体，包含 thread_id。
        current_user: 当前登录用户。
        task_manager: TaskManager 实例。
        thread_service: ThreadService 实例（用于 thread_id 属主校验）。

    Returns:
        dict: 包含 success 字段，表示是否成功找到并取消了任务。
    """
    if req.thread_id:
        thread = await thread_service.get_thread(req.thread_id, current_user.id)
        if not thread:
            raise HTTPException(status_code=403, detail="无权访问该会话或会话不存在")
    else:
        raise HTTPException(status_code=422, detail="缺少 thread_id 参数")

    success = await task_manager.cancel_task(req.thread_id)
    return {"success": success}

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

    effective_custom_mode = _resolve_custom_mode(req.custom_mode, current_user)
    _logger.info("用户 %s 恢复对话：thread_id=%s, approved=%s, custom_mode=%s",
                current_user.username, req.thread_id, req.approved_indices, effective_custom_mode)

    return await chat_service.chat_resume(
        current_user.id,
       {"approved_indices": req.approved_indices},
        req.thread_id,
        req.model_name,
        effective_custom_mode,
         )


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
