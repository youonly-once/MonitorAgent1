"""
LLM 容器模块。

负责管理大语言模型实例的创建，以及将 MCP 工具 + RAG 工具绑定到模型上，
生成支持工具调用的 llm_with_tools 实例。

支持多模型配置：
- 配置文件中可定义多个模型（llms 字典）
- 通过模型名称动态获取对应模型实例
- 保留单模型兼容模式（default_llm）

支持额外工具注入（如 RAG 检索工具）：
- 通过 extra_tools 依赖注入额外工具列表
- 工厂函数会自动合并 MCP 工具与额外工具
"""

from dependency_injector import containers, providers
import logging
from app.core.llm.llm_factory import create_llm_with_tools
from app.agent.prompts.engine import load_prompt_template_engine

_logger = logging.getLogger(__name__)
def create_llms_factory(settings, mcp_tools, extra_tools=None):
    """
    根据配置创建所有模型实例的工厂函数。

    Args:
        settings: 应用配置对象，需包含 llms 字典。
        mcp_tools: MCP 工具对象列表。
        extra_tools: 额外工具对象列表（如 RAG 检索工具），会与 mcp_tools 合并。

    Returns:
        dict: 模型标识到已绑定工具的模型实例的映射，包含 default_llm 字符串键。
    """
    llms = {}
    if settings.llms:

        for model_key, llm_config in settings.llms.items():
            if isinstance(llm_config, str):
                llms[model_key] = llm_config
                continue
            _logger.info("创建 模型: model=%s, base_url=%s", llm_config.model, llm_config.base_url)
            llms[model_key] = create_llm_with_tools(
                llm_config=llm_config,
                mcp_tools=mcp_tools,
                extra_tools=extra_tools,
            )
    return llms


class LLMContainer(containers.DeclarativeContainer):
    """
    LLM 子容器。

    Attributes:
        settings: 外部注入的配置依赖。
        mcp_tools: 外部注入的 MCP 工具列表依赖。
        extra_tools: 外部注入的额外工具列表依赖（如 RAG 检索工具）。
        llms: 多模型实例字典，键为模型标识，值为已绑定工具的模型实例。
        prompt_engine: 提示词模板引擎单例。
    """

    settings = providers.Dependency()
    mcp_tools = providers.Dependency()
    extra_tools = providers.Dependency()

    llms = providers.Singleton(
        create_llms_factory,
        settings=settings,
        mcp_tools=mcp_tools,
        extra_tools=extra_tools,
    )

    prompt_engine = providers.Singleton(
        load_prompt_template_engine,
        settings=settings,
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

