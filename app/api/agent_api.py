from typing import TypedDict

from fastapi import APIRouter
import uvicorn
from langgraph.types import Command

from app.agent.event_agent.graph import create_event_graph
from langchain_core.messages import HumanMessage

router = APIRouter(
    prefix="/agent",
    tags=["Agent"]
)
graph=create_event_graph()

@router.get("/chat", response_model=list|str)
def chat(msg:str):

    result = agent_invoke("1", HumanMessage(content=msg))
    if "__interrupt__" in result:
        return (result["__interrupt__"][-1]).value["tool"]
    return result["messages"][-1].content

@router.get("/resume", response_model=str)
def resume(approved:bool,user_id:str = '1'):
    config={
        "configurable":{
            "thread_id":user_id
        }
    }
    result = graph.invoke(Command(resume={"approved": approved}), config)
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

def agent_invoke(user_id,message):


    config={
        "configurable":{
            "thread_id":user_id
        }
    }


    return graph.invoke(
        {
          "messages":[message]
        },
        config=config
    )

def agent_stream(user_id,message):


    config={
        "configurable":{
            "thread_id":user_id
        }
    }


    return graph.stream(
        {
          "messages":[message]
        },
        config=config
    )