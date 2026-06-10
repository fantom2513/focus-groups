"""Конфиг сервиса из .env через pydantic-settings."""
from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    # LLM (vLLM / OpenAI-совместимый эндпоинт) — те же переменные, что у umux-api
    # (VLLM_* / UMUX_LLM_TIMEOUT), новых имён не вводим: значения задаются отдельно
    # в окружении каждого контейнера в docker-compose.
    llm_url: str = Field(default="", validation_alias="VLLM_URL")
    llm_model: str = Field(default="", validation_alias="VLLM_MODEL")
    llm_api_key: str | None = Field(default=None, validation_alias="VLLM_API_KEY")
    llm_timeout_seconds: int = Field(default=180, validation_alias="UMUX_LLM_TIMEOUT")
    llm_temperature: float = Field(default=0.1, validation_alias="VLLM_TEMPERATURE")
    llm_structured_output: bool = Field(default=True, validation_alias="VLLM_STRUCTURED_OUTPUT")
    llm_response_format_mode: str = Field(default="json_schema", validation_alias="LLM_RESPONSE_FORMAT_MODE")
    llm_ssl_verify: bool = Field(default=True, validation_alias="VLLM_SSL_VERIFY")


settings = Settings()
