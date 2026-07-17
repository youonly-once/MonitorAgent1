from dependency_injector import containers, providers

from core.container.agent_container import AgentContainer
from core.container.config_container import ConfigContainer
from core.container.db_container import DbContainer
from core.container.llm_container import LLMContainer
from core.container.mcp_container import McpContainer


class AppContainer(containers.DeclarativeContainer):

    config_container = providers.Container(
        ConfigContainer
    )

    db_container = providers.Container(
        DbContainer,
        settings=config_container.settings
    )

    mcp_container = providers.Container(
        McpContainer,
        settings=config_container.settings
    )

    llm_container = providers.Container(
        LLMContainer,
        settings=config_container.settings,
        mcp_tools=mcp_container.mcp_tools,
    )

    agent_container = providers.Container(
        AgentContainer,
        mcp_tools=mcp_container.mcp_tools,
        checkpointer=db_container.checkpointer,
        llm_with_tools=llm_container.llm_with_tools,
    )
