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
        以 SSE 流式方式执行对话（基于 astream_events v2）。

        Args:
            user_id: 用户唯一标识。
            msg: 用户输入的原始文本消息。

        Returns:
            StreamingResponse: SSE 流式响应。
        """
        config = {"configurable": {"thread_id": user_id}}
        return await self.agent_stream_output(self.graph.astream_events(
            {"messages": [HumanMessage(content=msg)]},
            config=config,
            version="v2"
        ))

    async def agent_stream_output(self,stream):
        """
        将 LangGraph 的 astream_events 异步迭代器包装为 FastAPI StreamingResponse。

        主要处理两类事件：
        - on_chat_model_stream: 提取 LLM 流式输出的文本内容并 yield；
        - 流结束后检查 state.interrupts，若存在中断则 yield 中断信息。

        Args:
            stream: LangGraph astream_events 返回的异步事件流。

        Returns:
            StreamingResponse: SSE 格式的流式响应。
        """
        config = {
            "configurable": {
                "thread_id": "1"
            }
        }

        async def event_generator():
            try:
                # 使用 astream_events 可以捕获所有事件
                async for event in stream:
                    # 处理消息流
                    if event["event"] == "on_chat_model_stream":
                        chunk = event["data"]["chunk"]
                        if chunk.content:
                            yield chunk.content

                # 第二步：流结束后检查是否有中断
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