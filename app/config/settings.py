# config/settings.py

import os

from pydantic import BaseModel
from pydantic_settings import BaseSettings, SettingsConfigDict
from config.loader import load_yaml

class MCPServerConfig(BaseModel):
    url: str
    transport: str = "streamable_http"
    headers: dict[str, str]


class Settings(BaseSettings):

    # 大模型
    dashscope_api_key: str


    # MCP服务
    mcp_servers: dict[str, MCPServerConfig]


    # LangGraph checkpoint
    CHECKPOINTER_TYPE: str = "memory"

    SQLITE_PATH: str = "./data/checkpoints.db"


    # API
    API_HOST: str = "127.0.0.1"
    API_PORT: int = 8000


    LOG_LEVEL: str = "INFO"


    model_config = SettingsConfigDict(
        env_file=f".env.{os.getenv('APP_ENV','development')}",
        env_file_encoding="utf-8",
        extra="ignore"
    )
config_data = load_yaml(
    "config/config.development.yaml"
)


settings = Settings(
    **config_data
)
