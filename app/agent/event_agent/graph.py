from langchain_core.messages import HumanMessage
from langgraph.constants import START
from langgraph.graph import StateGraph
from langgraph.prebuilt import ToolNode

from .nodes import LlmNode, ConfirmNode
from .router import *
from .state import EventState


def create_event_graph(mcp_tools, checkpointer, llm_with_tools):
    builder = StateGraph(EventState)

    # 直接实例化节点
    llm_node = LlmNode(llm_with_tools)
    confirm_node = ConfirmNode(llm_with_tools)

    builder.add_node("llm", llm_node)
    builder.add_node("confirm", confirm_node)
    builder.add_node("tool", ToolNode(mcp_tools))

    builder.add_edge(START, "llm")

    builder.add_conditional_edges(
        "llm",
        tool_router,
        {
            "confirm": "confirm",
            END: END
        }
    )

    builder.add_conditional_edges(
        "confirm",
        confirm_router,
        {
            "tool": "tool",
            "llm": "llm",
            END: END
        }
    )

    builder.add_edge("tool", "llm")

    return builder.compile(
        checkpointer=checkpointer
    )
