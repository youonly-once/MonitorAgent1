import asyncio
import threading
from typing import TypedDict

from fastapi import APIRouter
import uvicorn
from langgraph.types import Command
from starlette.responses import StreamingResponse

from app.agent.event_agent.graph import create_event_graph
from langchain_core.messages import HumanMessage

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
    async def event_generator():
        async for chunk in await agent_stream("1", HumanMessage(content=msg)):
            if "__interrupt__" in chunk:
                for i in range(10):
                    yield f"测试流:{i}"
                    await asyncio.sleep(1)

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


@router.get("/resume", response_model=str)
async def resume(approved:bool,user_id:str = '1'):
    config={
        "configurable":{
            "thread_id":user_id
        }
    }
    result = await graph.ainvoke(Command(resume={"approved": approved}), config)
    if "__interrupt__" in result:

        return result["__interrupt__"][-1].value


    return  result["messages"][-1].content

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

async def agent_stream(user_id,message):


    config={
        "configurable":{
            "thread_id":user_id
        }
    }


    return graph.astream(
        {
          "messages":[message]
        },
        config=config
    )