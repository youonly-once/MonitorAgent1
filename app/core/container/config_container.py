from dependency_injector import containers, providers

from app.config.settings import load_settings


class ConfigContainer(containers.DeclarativeContainer):
   settings = providers.Singleton(
      load_settings
   )
