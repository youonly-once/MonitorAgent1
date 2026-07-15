import asyncio
import threading
from typing import TypedDict

import json
from fastapi import APIRouter
import uvicorn
from langgraph.types import Command
from starlette.responses import StreamingResponse

from app.agent.event_agent.graph import create_event_graph
from langchain_core.messages import HumanMessage

from utils.image_tool import display_graph

router = APIRouter(
    prefix="/agent",
    tags=["Agent"]
)
graph=create_event_graph()

@router.get("/chat", response_model=list|str)
async def chat(msg:str):
    print(threading.current_thread())
    result = await agent_invoke("1", HumanMessage(content=msg))
    if "__interrupt__" in result:
        return (result["__interrupt__"][-1]).value["tool"]
    return result["messages"][-1].content


@router.get("/chat-stream")
async def chat_stream(msg: str):
   return await agent_stream_messages("1",msg)


@router.get("/resume", response_model=str)
async def resume(approved:bool,user_id:str = '1'):
    config={
        "configurable":{
            "thread_id":user_id
        }
    }
    result = graph.astream_events(Command(resume={"approved": approved}), config)
    return await agent_stream_output(result)


@router.get("/health")
def health():
    """
    健康检查
    """
    return {"status": "ok"}

@router.get("/.well-known/appspecific/com.chrome.devtools.json")
def chrome_devtools():
    return {}

async def agent_invoke(user_id,message):
    config={
        "configurable":{
            "thread_id":user_id
        }
    }


    return await graph.ainvoke(
        {
          "messages":[message]
        },
        config=config
    )
async def agent_stream(user_id,msg:str):
    config={
        "configurable":{
            "thread_id":user_id
        }
    }

    async def event_generator():
        async for chunk in await graph.astream(HumanMessage(content=msg), config=config):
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


async def agent_stream_messages(user_id: str, msg: str):
    config = {"configurable": {"thread_id": user_id}}
    return await agent_stream_output(graph.astream_events(
                    {"messages": [HumanMessage(content=msg)]},
                    config=config,
                    version="v2"
            ))



async def agent_stream_output(stream):
    config={
        "configurable":{
            "thread_id":"1"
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
            state = await graph.aget_state(config)
            if state and hasattr(state, 'interrupts') and state.interrupts:
                interrupt_data = state.interrupts[-1].value
                yield  interrupt_data['content']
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