"""
Agent 业务服务模块。

封装对 LangGraph 编译后图实例的各种调用方式，包括同步调用、
流式调用以及中断恢复等高层操作。
"""

from langchain_core.messages import HumanMessage
from langgraph.types import Command
from starlette.responses import StreamingResponse


class AgentService:
    """
    Agent 服务类，负责与 LangGraph 交互。

    Attributes:
        graph: 编译后的 LangGraph 状态图实例。
    """

    def __init__(self, graph):
        """
        初始化 AgentService。

        Args:
            graph: 编译后的 LangGraph 图实例。
        """
        self.graph = graph

    async def agent_invoke(self,user_id, message):
        """
        单次调用图实例，完成一次完整的推理或工具执行流程。

        Args:
            user_id: 用户唯一标识，用于线程隔离。
            message: 用户发送的消息对象（HumanMessage）。

        Returns:
            dict: 图执行结束后的完整状态字典。
        """
        config = {
            "configurable": {
                "thread_id": user_id
            }
        }

        return await self.graph.ainvoke(
            {
                "messages": [message]
            },
            config=config
        )

    async def agent_stream(self,user_id, msg: str):
        """
        以 SSE 流式方式执行对话（基于 astream）。

        Args:
            user_id: 用户唯一标识。
            msg: 用户输入的原始文本消息。

        Returns:
            StreamingResponse: SSE 流式响应。
        """
        config = {
            "configurable": {
                "thread_id": user_id
            }
        }

        async def event_generator():
            async for chunk in await self.graph.astream(HumanMessage(content=msg), config=config):
                if "__interrupt__" in chunk:
                    yield f"data: {str((chunk['__interrupt__'][-1]).value['tool'])}\n\n"
                    return
                for node_name, node_output in chunk.items():
                    if "messages" in node_output:
                        msg_obj = node_output["messages"][-1]
                        content = msg_obj.content

                        if isinstance(content, list):
                            content = str(content[0]) if content else ""
                        elif content is None:
                            content = ""

                        if content:
                            yield f"data: {content}\n\n"

            yield "data: [DONE]\n\n"

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
                "Connection": "keep-alive",
            }
        )

    async def agent_stream_messages(self,user_id: str, msg: str):
        """
        以 SSE 流式方式执行对话（基于 astream 多模式流）。

        同时捕获 LLM 流式输出（messages 模式）和节点通过 get_stream_writer
        推送的中间状态信息（custom 模式），确保前端能看到工具执行状态、
        错误信息等中间消息，而非仅最终回复。

        Args:
            user_id: 用户唯一标识。
            msg: 用户输入的原始文本消息。

        Returns:
            StreamingResponse: SSE 流式响应。
        """
        config = {"configurable": {"thread_id": user_id}}
        stream =  self.graph.astream(
            {"messages": [HumanMessage(content=msg)]},
            config=config,
            stream_mode=["messages", "custom"]
        )
        return await self.agent_stream_output(stream, user_id)

    async def agent_stream_output(self, stream, thread_id: str = "1"):
        """
        将 LangGraph 的多模式 astream 异步迭代器包装为 FastAPI StreamingResponse。

        同时处理两类流模式：
        - messages: LLM 流式输出的文本内容（token 级）；
        - custom: 节点通过 get_stream_writer 推送的中间状态信息
          （如"正在执行工具"、错误信息等）。

        流结束后检查 state.interrupts，若存在中断则 yield 中断信息。

        Args:
            stream: LangGraph astream 返回的异步流（stream_mode=["messages", "custom"]）。
            thread_id: 线程 ID，用于流结束后检查中断状态。

        Returns:
            StreamingResponse: SSE 格式的流式响应。
        """
        config = {
            "configurable": {
                "thread_id": thread_id
            }
        }

        async def event_generator():
            try:
                async for mode, data in stream:
                    if mode == "messages":
                        # messages 模式: data 为 (chunk, metadata)
                        chunk, metadata = data
                        if chunk.content:
                            yield chunk.content
                    elif mode == "custom":
                        # custom 模式: data 为 writer 推送的中间消息
                        if data:
                            yield str(data)

                # 流结束后检查是否有中断
                state = await self.graph.aget_state(config)
                if state and hasattr(state, 'interrupts') and state.interrupts:
                    interrupt_data = state.interrupts[-1].value
                    yield interrupt_data['content']
                    return
                yield "data: [DONE]\n\n"

            except Exception as e:
                yield str(e)
                yield "data: [DONE]\n\n"

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
                "Connection": "keep-alive",
            }
        )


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