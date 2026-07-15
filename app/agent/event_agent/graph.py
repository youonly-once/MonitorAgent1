from langgraph.graph import StateGraph
from langgraph.prebuilt import ToolNode
from langgraph.checkpoint.memory import InMemorySaver

from .state import EventState
from .nodes import *
from .router import *
from langgraph.constants import START,END



def create_event_graph():


    builder=StateGraph(
        EventState
    )


    builder.add_node(
        "llm",
        llm_node
    )


    builder.add_node(
        "confirm",
        confirm_node
    )


    builder.add_node(
        "tool",
        ToolNode(tools)
    )


    builder.add_edge(
        START,
        "llm"
    )


    builder.add_conditional_edges(
        "llm",
        tool_router,
        {
            "confirm":"confirm",
            END:END
        }
    )


    builder.add_conditional_edges(
        "confirm",
        confirm_router,
        {
            "tool":"tool",
            "llm":"llm",
            END:END

        }
    )


    builder.add_edge(
        "tool",
        "llm"
    )


    return builder.compile(
        checkpointer=InMemorySaver()
    )