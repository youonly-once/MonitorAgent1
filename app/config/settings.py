import os
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):

    dashscope_api_key:str
    model_config = SettingsConfigDict(
        env_file=os.path.join(os.path.dirname(os.path.dirname(__file__)), ".env"),
        env_file_encoding="utf-8"
    )

settings = Settings()