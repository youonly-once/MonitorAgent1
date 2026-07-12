from langgraph.config import get_stream_writer
from app.llm.tongyi_llm import get_llm
from tools.weather import *


llm=get_llm()


tools=[
    get_temperature,get_humidity
]


llm_with_tools=llm.bind_tools(tools)



def llm_node(state):

    writer=get_stream_writer()

    writer(
        "进入LLM节点"
    )


    response=llm_with_tools.invoke(
        state["messages"]
    )


    return {
        "messages":[response]
    }



def confirm_node(state):


    from langgraph.types import interrupt


    tool_call=(
        state["messages"][-1]
        .tool_calls
    )


    result=interrupt(
        {
            "type":"tool_confirm",
            "tool":tool_call,
        }
    )


    return {
        "approved":
            result["approved"]
    }