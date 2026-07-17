from langchain_core.messages import HumanMessage
from langgraph.types import Command
from starlette.responses import StreamingResponse


class AgentService:

    def __init__(self, graph):
        self.graph = graph

    async def agent_invoke(self,user_id, message):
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
        config = {"configurable": {"thread_id": user_id}}
        return await self.agent_stream_output(self.graph.astream_events(
            {"messages": [HumanMessage(content=msg)]},
            config=config,
            version="v2"
        ))

    async def agent_stream_output(self,stream):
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

        config = {
            "configurable": {
                "thread_id": user_id
            }
        }

        return await self.graph.aget_state(config)