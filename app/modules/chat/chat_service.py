"""
Agent 业务服务模块。

封装对 LangGraph 编译后图实例的各种调用方式，包括同步调用、
流式调用以及中断恢复等高层操作。
"""
import asyncio
import json
import logging
import re
import uuid

from langchain_core.messages import HumanMessage, ToolMessage
from langgraph.types import Command
from starlette.responses import StreamingResponse

from app.agent.event_agent.nodes import GroupSelectNode
from app.modules.chat.task_manager import TaskManager

_logger = logging.getLogger(__name__)


class ChatService:
    """
    Agent 服务类，负责与 LangGraph 交互。

    Attributes:
        graph: 编译后的 LangGraph 状态图实例。
        thread_service: 会话管理服务实例，用于惰性创建 thread / 校验属主。
            仅在需要惰性创建 thread / 拉取历史等场景下使用。
    """

    def __init__(self, graph, thread_service=None,task_manager:TaskManager = None):
        """
        初始化 ChatService。

        Args:
            graph: 编译后的 LangGraph 图实例。
            thread_service: 可选的 ThreadService 实例，用于会话元数据管理。
        """
        self.graph = graph
        self.thread_service = thread_service
        self.task_manager = task_manager
    async def chat_resume(self, user_id: str, msg: dict, thread_id: str, model_name: str | None = None, custom_mode: bool = False):
        """
        以 SSE 流式方式执行对话（基于 astream 多模式流）。

        同时捕获 LLM 流式输出（messages 模式）和节点通过 get_stream_writer
        推送的中间状态信息（custom 模式），确保前端能看到工具执行状态、
        错误信息等中间消息，而非仅最终回复。

        惰性会话创建策略（ChatGPT 式）：
        - thread_id 为空时由本方法生成 UUID 作为 thread_id 传给 LangGraph；
        - 流正常结束后（未中断），若该 thread_id 在 auth DB 中尚无记录，
          则按首条用户消息前若干字符创建 thread 记录；
        - 通过 SSE 末尾的 `event: thread_created` 事件把 thread_id 推回前端，
          前端据此替换 URL（router.replace）并更新 sidebar。

        Args:
            user_id: 用户唯一标识。
            msg: 用户输入的原始文本消息。
            thread_id: 可选的会话 ID。前端切换历史会话时传入；
                新建会话场景下传 None，由本方法生成。
            model_name: 可选的模型名称，指定使用哪个 LLM 模型。
            custom_mode: 是否启用 custom 模式，显示工具执行中间状态。

        Returns:
            StreamingResponse: SSE 流式响应。
        """
        _logger.info("恢复对话：user_id=%s, thread_id=%s, custom_mode=%s", user_id, thread_id, custom_mode)
        config = {
            "configurable": {
                "thread_id": thread_id
            }
        }
        # 根据 custom_mode 决定是否订阅 custom 流模式
        stream_mode = ["messages", "custom"] if custom_mode else ["messages"]
        stream = self.graph.astream(
            Command(resume=msg),
            stream_mode=stream_mode,
            subgraphs=True,
            config=config)

        return await self.astream_output(stream, thread_id, user_id, None, False)


    async def chat_astream(self, user_id: str, msg: str, thread_id: str = None, model_name: str | None = None, custom_mode: bool = False):
        """
        以 SSE 流式方式执行对话（基于 astream 多模式流）。

        同时捕获 LLM 流式输出（messages 模式）和节点通过 get_stream_writer
        推送的中间状态信息（custom 模式），确保前端能看到工具执行状态、
        错误信息等中间消息，而非仅最终回复。

        惰性会话创建策略（ChatGPT 式）：
        - thread_id 为空时由本方法生成 UUID 作为 thread_id 传给 LangGraph；
        - 流正常结束后（未中断），若该 thread_id 在 auth DB 中尚无记录，
          则按首条用户消息前若干字符创建 thread 记录；
        - 通过 SSE 末尾的 `event: thread_created` 事件把 thread_id 推回前端，
          前端据此替换 URL（router.replace）并更新 sidebar。

        Args:
            user_id: 用户唯一标识。
            msg: 用户输入的原始文本消息。
            thread_id: 可选的会话 ID。前端切换历史会话时传入；
                新建会话场景下传 None，由本方法生成。
            model_name: 可选的模型名称，指定使用哪个 LLM 模型。
            custom_mode: 是否启用 custom 模式，显示工具执行中间状态。

        Returns:
            StreamingResponse: SSE 流式响应。
        """
        _logger.info("开始对话：user_id=%s, thread_id=%s, custom_mode=%s, msg_len=%d",
                     user_id, thread_id, custom_mode, len(msg))
        is_new_thread = not thread_id
        if is_new_thread:
            thread_id = str(uuid.uuid4())
            _logger.info("创建新会话：thread_id=%s", thread_id)

        config = {"configurable": {"thread_id": thread_id}}
        input_state = {"messages": [HumanMessage(content=msg)],"selected_groups":[]}
        if model_name:
            input_state["model_name"] = model_name

        # 根据 custom_mode 决定是否订阅 custom 流模式
        stream_mode = ["messages", "custom"] if custom_mode else ["messages"]
        stream = self.graph.astream(
            input_state,
            config=config,
            stream_mode=stream_mode, subgraphs=True
        )
        return await self.astream_output(stream, thread_id, user_id, msg, is_new_thread)


    async def astream_output(
        self,
        stream,
        thread_id: str,
        user_id: str = None,
        first_msg: str = None,
        is_new_thread: bool = False,
    ):
        """
        将 LangGraph 的多模式 astream 异步迭代器包装为 FastAPI StreamingResponse。

        处理两类流模式：
        - messages: LLM 流式输出的文本内容（token 级）；
        - custom: 节点通过 get_stream_writer 推送的中间状态信息
          （如"正在执行工具"、错误信息等）。
          custom 流是否存在由上游 stream_mode 参数决定，此处直接透传。

        流结束后检查 state.interrupts，若存在中断则 yield 中断信息。

        SSE 事件格式：
        - 普通文本 chunk：直接 yield（裸文本，与历史兼容）；
        - 会话创建事件：`event: thread_created\\ndata: {...}\\n\\n`；
        - 结束标记：`data: [DONE]\\n\\n`。

        Args:
            stream: LangGraph astream 返回的异步流。
            thread_id: 线程 ID，用于流结束后检查中断状态。
            user_id: 当前用户 ID（惰性创建 thread 时使用）。
            first_msg: 首条用户消息（用于生成会话标题）。
            is_new_thread: 是否为新创建的会话。True 时流结束后写入 thread 表。

        Returns:
            StreamingResponse: SSE 格式的流式响应。
        """
        config = {
            "configurable": {
                "thread_id": thread_id
            }
        }

        async def event_generator():
            current = asyncio.current_task()
            if self.task_manager:
                await self.task_manager.register_task(thread_id, current)
            try:
                async for event in stream:
                    # subgraphs=True:
                    # (namespace, mode, data)
                    if len(event) == 3:
                        namespace, mode, data = event

                    # subgraphs=False:
                    # (mode, data)
                    elif len(event) == 2:
                        mode, data = event

                    else:
                        yield str(event)
                        continue
                    if mode == "messages":
                        # messages 模式: data 为 (chunk, metadata)#节点返回新的key为messages的值时会输出
                        chunk, metadata = data
                        if chunk.content:
                            if isinstance(chunk,ToolMessage):
                               continue
                            if metadata.get('langgraph_node') == GroupSelectNode.NAME:
                                continue
                            yield chunk.content
                    elif mode == "custom":
                        # custom 模式: data 为 writer 推送的中间消息
                        # 加 blockquote 前缀，前端以次要信息样式渲染
                        if data:
                            text = str(data).strip()
                            if text == '---':
                                yield data
                            else:
                                text = re.sub(r'\*\*(.+?)\*\*', r'\1', text)
                                yield f"\n> {text}"



                # 流结束后检查是否有中断
                state = await self.graph.aget_state(config)
                interrupted = state and hasattr(state, 'interrupts') and state.interrupts
                if interrupted:
                    # 中断场景下同样要把 thread_id 推给前端，
                    # 否则新会话首次触发工具审批时 handleResume 拿不到 thread_id
                    if is_new_thread and self.thread_service and user_id:
                        thread = await self._try_create_thread(user_id, thread_id, first_msg)
                        if thread:
                            payload = json.dumps({
                                "id": thread.id,
                                "title": thread.title,
                                "created_at": thread.created_at.isoformat() if thread.created_at else None,
                                "updated_at": thread.updated_at.isoformat() if thread.updated_at else None,
                            }, ensure_ascii=False)
                            yield f"event: thread_created\ndata: {payload}\n\n"

                    interrupt_data = state.interrupts[-1].value
                    # 批量审批：interrupt_data 包含 tools 列表
                    # 用专用 SSE 事件格式输出，前端据此区分中断数据与普通文本
                    interrupt_payload = json.dumps(interrupt_data, ensure_ascii=False, default=str)
                    yield f"event: tool_interrupt\ndata: {interrupt_payload}\n\n"
                    return

                # 正常结束：若是新会话，创建 thread 记录并推送 thread_created 事件
                if is_new_thread and self.thread_service and user_id:
                    thread = await self._try_create_thread(user_id, thread_id, first_msg)
                    if thread:
                        # SSE 多事件格式：event 行 + data 行
                        payload = json.dumps({
                            "id": thread.id,
                            "title": thread.title,
                            "created_at": thread.created_at.isoformat() if thread.created_at else None,
                            "updated_at": thread.updated_at.isoformat() if thread.updated_at else None,
                        }, ensure_ascii=False)
                        yield f"event: thread_created\ndata: {payload}\n\n"

                yield "data: [DONE]\n\n"
                _logger.info("对话完成：thread_id=%s, user_id=%s", thread_id, user_id)
            except asyncio.CancelledError as e:
                _logger.warning("对话被用户取消：thread_id=%s, user_id=%s", thread_id, user_id)
                yield '\n<span style="color:red">用户取消</span>'
                yield "data: [DONE]\n\n"
            except Exception as e:
                _logger.exception("对话异常：thread_id=%s, user_id=%s, error=%s", thread_id, user_id, str(e))
                yield '\n<span style="color:red">'+str(e)+'</span>'
                yield "data: [DONE]\n\n"
            finally:
                if self.task_manager:
                    await self.task_manager.remove_task(thread_id, current)

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
                "Connection": "keep-alive",
            }
        )

    async def _try_create_thread(self, user_id: str, thread_id: str, first_msg: str):
        """
        安全地创建会话记录。已存在或失败时静默返回 None。

        Args:
            user_id: 用户 ID。
            thread_id: 会话 ID。
            first_msg: 首条消息，用于生成标题。

        Returns:
            Thread | None: 创建成功返回 Thread，否则 None。
        """
        if not self.thread_service or not first_msg:
            return None
        try:
            existing = await self.thread_service.get_thread(thread_id, user_id)
            if existing:
                return existing
            title = first_msg.strip().splitlines()[0][:30] or "新会话"
            return await self.thread_service.create_thread(
                user_id=user_id, title=title, thread_id=thread_id
            )
        except Exception:
            # 创建失败不应影响主流程，但记录日志便于排查
            _logger.exception("创建 thread 记录失败：thread_id=%s, user_id=%s", thread_id, user_id)
            return None

    async def get_thread_messages(self, thread_id: str):
        """
        从 checkpointer 拉取指定会话的全部消息。

        增量压缩策略下 messages 数组**不再删除任何原始消息**，压缩结果存于
        compressed_summary 单独字段，因此直接从当前 state 快照读取即可拿到
        完整历史，无需遍历 state_history。

        不做权限校验（由 API 层负责），只负责读 LangGraph 状态。

        Args:
            thread_id: 会话 ID。

        Returns:
            list[dict]: 消息列表，每项含 role / content 字段。
        """
        from langchain_core.messages import (
            AIMessage, HumanMessage, SystemMessage, ToolMessage,
        )

        config = {"configurable": {"thread_id": thread_id}}

        def _message_to_dict(m):
            """将单条消息转换为前端展示的 dict，返回 None 表示应跳过。"""
            content = getattr(m, "content", "") or ""

            # 兼容：若存在旧版以 HumanMessage 形式注入的摘要消息，仍需过滤
            if isinstance(content, str) and content.startswith(
                "以下是更早对话的摘要"
            ):
                return None

            if isinstance(m, HumanMessage):
                role = "user"
            elif isinstance(m, AIMessage):
                role = "ai"
            elif isinstance(m, SystemMessage):
                role = "system"
            elif isinstance(m, ToolMessage):
                return None
            else:
                role = "system"

            if isinstance(content, list):
                content = "".join(
                    item.get("text", "") if isinstance(item, dict) else str(item)
                    for item in content
                )
            elif content is None:
                content = ""

            # 跳过空内容的 AIMessage（如纯工具调用）
            if role == "ai" and not content:
                return None

            return {"role": role, "content": content}

        # 增量压缩模式：当前 state.messages 已包含完整历史，直接读取
        state = await self.graph.aget_state(config)
        if not state or not state.values:
            return []
        messages = state.values.get("messages", [])
        result = []
        seen_ids = set()
        for m in messages:
            mid = getattr(m, "id", None)
            if not mid or mid in seen_ids:
                continue
            seen_ids.add(mid)
            item = _message_to_dict(m)
            if item is not None:
                result.append(item)
        return result

    async def delete_thread_state(self, thread_id: str) -> None:
        """
        删除 checkpointer 中指定会话的全部状态。

        Args:
            thread_id: 会话 ID。
        """
        config = {"configurable": {"thread_id": thread_id}}
        # LangGraph 提供 adelete_state 用于删除整个 thread 的 checkpoint
        try:
            await self.graph.adelete_state(config)
        except Exception:
            # 部分简易 checkpointer（如 MemorySaver）可能不支持，忽略
            pass


    async def get_state(self, user_id):
        """
        获取指定用户线程的当前状态。

        Args:
            user_id: 用户唯一标识。

        Returns:
            Any: 当前线程的状态对象。
        """

        config = {
            "configurable": {
                "thread_id": user_id
            }
        }

        return await self.graph.aget_state(config)