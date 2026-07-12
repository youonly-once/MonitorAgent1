from langgraph.constants import END



def tool_router(state):

    message=state["messages"][-1]


    if message.tool_calls:

        return "confirm"


    return END



def confirm_router(state):


    if state["approved"]:

        return "tool"


    return END