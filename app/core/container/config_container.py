"""
配置容器模块。

负责封装 Settings 单例的创建逻辑，为上层容器提供统一配置入口。
"""

from dependency_injector import containers, providers

from app.core.config.settings import load_settings


class ConfigContainer(containers.DeclarativeContainer):
    """
    配置子容器。

    Attributes:
        settings: 全局配置单例，包含 API、LLM、数据库及 MCP 等所有配置项。
    """
    settings = providers.Singleton(
      load_settings
    )
