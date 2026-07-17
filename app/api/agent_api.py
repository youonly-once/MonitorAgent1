import sys
import sys
import threading
from dependency_injector.wiring import inject, Provide

from fastapi import APIRouter
from langchain_core.messages import HumanMessage
from langgraph.types import Command
from starlette.responses import StreamingResponse

from core.container.app_container import AppContainer

router = APIRouter(
    prefix="/agent",
    tags=["Agent"]
)

@inject
@router.get("/chat", response_model=list|str)
async def chat(msg:str,
    service=Provide[
        AppContainer.agent_container.agent_service
    ]):
    print(threading.current_thread())
    result = await service.agent_invoke("1", HumanMessage(content=msg))
    if "__interrupt__" in result:
        return (result["__interrupt__"][-1]).value["tool"]
    return result["messages"][-1].content

"""
inject一定要在下方 否则注入不成功
"""
@router.get("/chat-stream")
@inject#
async def chat_stream(msg: str,
    service=Provide[
        AppContainer.agent_container.agent_service
    ]):
    print(threading.current_thread())
    return await service.agent_stream_messages("1",msg)


@router.get("/resume", response_model=str)
@inject
async def resume(approved:bool,user_id:str = '1',
    service=Provide[
        AppContainer.agent_container.agent_service
    ]):
    config={
        "configurable":{
            "thread_id":user_id
        }
    }
    result = service.graph.astream_events(Command(resume={"approved": approved}), config)
    return await service.agent_stream_output(result)
