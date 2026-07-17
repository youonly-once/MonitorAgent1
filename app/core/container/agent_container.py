from dependency_injector import containers, providers

from agent.event_agent.graph import create_event_graph
from app.services.agent_service import AgentService


class AgentContainer(containers.DeclarativeContainer):
    mcp_tools = providers.Dependency()
    checkpointer = providers.Dependency()
    llm_with_tools = providers.Dependency()

    graph = providers.Singleton(
        create_event_graph,
        mcp_tools=mcp_tools,
        checkpointer=checkpointer,
        llm_with_tools=llm_with_tools,
    )

    agent_service = providers.Factory(
        AgentService,
        graph=graph
    )
