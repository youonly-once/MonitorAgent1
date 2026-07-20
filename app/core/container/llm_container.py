"""
LLM 容器模块。

负责管理大语言模型实例的创建，以及将 MCP 工具绑定到模型上，
生成支持工具调用的 llm_with_tools 实例。

支持多模型配置：
- 配置文件中可定义多个模型（llms 字典）
- 通过模型名称动态获取对应模型实例
- 保留单模型兼容模式（default_llm）
"""

from dependency_injector import containers, providers

from core.llm.llm_factory import create_llm_with_tools
from agent.prompts.engine import load_prompt_template_engine


def create_llms_factory(settings, mcp_tools):
    """
    根据配置创建所有模型实例的工厂函数。

    Args:
        settings: 应用配置对象，需包含 llms 字典。
        mcp_tools: MCP 工具对象列表。

    Returns:
        dict: 模型标识到已绑定工具的模型实例的映射，包含 default_llm 字符串键。
    """
    llms = {}
    if settings.llms:
        for model_key, llm_config in settings.llms.items():
            if isinstance(llm_config, str):
                llms[model_key] = llm_config
                continue
            llms[model_key] = create_llm_with_tools(
                llm_config=llm_config,
                mcp_tools=mcp_tools
            )
    return llms


class LLMContainer(containers.DeclarativeContainer):
    """
    LLM 子容器。

    Attributes:
        settings: 外部注入的配置依赖。
        mcp_tools: 外部注入的 MCP 工具列表依赖。
        llm: 基础大模型单例（未绑定工具），兼容旧接口。
        llm_with_tools: 已绑定 MCP 工具的大模型单例，兼容旧接口。
        llms: 多模型实例字典，键为模型标识，值为已绑定工具的模型实例。
        prompt_engine: 提示词模板引擎单例。
    """

    settings = providers.Dependency()
    mcp_tools = providers.Dependency()

    # llm = providers.Singleton(
    #     get_llm,
    #     settings=settings
    # )
    #
    # llm_with_tools = providers.Singleton(
    #     get_llm_with_tools,
    #     settings=settings,
    #     mcp_tools=mcp_tools
    # )

    llms = providers.Singleton(
        create_llms_factory,
        settings=settings,
        mcp_tools=mcp_tools
    )

    prompt_engine = providers.Singleton(
        load_prompt_template_engine,
        settings=settings
    )

    def get_llm_by_name(self, model_name: str):
        """
        根据模型名称获取对应的模型实例。

        Args:
            model_name: 模型标识（需在配置的 llms 字典中存在）。

        Returns:
            ChatOpenAI | None: 已绑定工具的模型实例，若不存在返回 None。
        """
        return self.llms.get(model_name)

    def get_default_llm(self):
        """
        获取默认模型实例。

        Returns:
            ChatOpenAI: 默认模型实例。
        """
        llms = self.llms()
        return llms[llms["default_llm"]]

