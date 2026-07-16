from langgraph.constants import START
from langgraph.graph import StateGraph
from langgraph.prebuilt import ToolNode

from core.container.db_container import container
from .nodes import *
from .router import *
from .state import EventState


def create_event_graph():
    builder = StateGraph(EventState)
    tools = McpContainer.tool_manager().get_tools()
    builder.add_node("llm", llm_node)
    builder.add_node("confirm", confirm_node)
    builder.add_node("tool", ToolNode(tools))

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
        checkpointer=container.get_checkpointer()
    )
graph=create_event_graph()