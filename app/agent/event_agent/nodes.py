from langgraph.config import get_stream_writer
from app.llm.tongyi_llm import get_llm
from tools.mcp_tool import get_monitor_mcp, get_test_async_mcp
from tools.weather import *


llm=get_llm()
import asyncio

mcp_tool = asyncio.run(get_monitor_mcp())
mcp_tool_async = asyncio.run(get_test_async_mcp())

tools=[
    get_temperature,get_humidity
]
tools.extend(mcp_tool)
tools.extend(mcp_tool_async)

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