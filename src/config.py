"""Конфиг сервиса из .env через pydantic-settings."""
from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        populate_by_name=True,
    )

    # LLM
    llm_url: str = Field(default="", validation_alias="VLLM_URL")
    llm_model: str = Field(default="", validation_alias="VLLM_MODEL")
    llm_api_key: str | None = Field(default=None, validation_alias="VLLM_API_KEY")
    llm_timeout_seconds: int = Field(default=180, validation_alias="UMUX_LLM_TIMEOUT")
    llm_temperature: float = Field(default=0.1, validation_alias="VLLM_TEMPERATURE")
    llm_structured_output: bool = Field(default=True, validation_alias="VLLM_STRUCTURED_OUTPUT")
    llm_ssl_verify: bool = Field(default=True, validation_alias="VLLM_SSL_VERIFY")
    llm_cooldown_seconds: float = Field(default=1.0, validation_alias="FG_LLM_COOLDOWN_SECONDS")
    llm_summary_temperature: float = Field(default=0.3, validation_alias="FG_LLM_SUMMARY_TEMPERATURE")
    llm_seed: int | None = Field(default=None, validation_alias="FG_LLM_SEED")

    # Embeddings
    embedding_url: str = Field(default="", validation_alias="FG_EMBEDDING_URL")
    embedding_model: str = Field(default="BAAI/bge-m3", validation_alias="FG_EMBEDDING_MODEL")
    embedding_api_key: str | None = Field(default=None, validation_alias="FG_EMBEDDING_API_KEY")

    # Reranker
    reranker_url: str = Field(default="", validation_alias="FG_RERANKER_URL")
    reranker_model: str = Field(default="BAAI/bge-reranker-v2-m3", validation_alias="FG_RERANKER_MODEL")
    reranker_api_key: str | None = Field(default=None, validation_alias="FG_RERANKER_API_KEY")

    # RAG
    rag_enabled: bool = Field(default=False, validation_alias="FG_RAG_ENABLED")
    rag_top_k: int = Field(default=5, validation_alias="FG_RAG_TOP_K")
    rag_top_n: int = Field(default=2, validation_alias="FG_RAG_TOP_N")

    # PostgreSQL
    focus_groups_database_url: str | None = Field(default=None, alias="FOCUS_GROUPS_DATABASE_URL")
    focus_groups_db_host: str = Field(default="localhost", alias="FOCUS_GROUPS_DB_HOST")
    focus_groups_db_port: int = Field(default=5432, alias="FOCUS_GROUPS_DB_PORT")
    focus_groups_db_name: str = Field(default="focus_groups_db", alias="FOCUS_GROUPS_DB_NAME")
    focus_groups_db_user: str = Field(default="fg_user", alias="FOCUS_GROUPS_DB_USER")
    focus_groups_db_password: str = Field(default="", alias="FOCUS_GROUPS_DB_PASSWORD")

    # Connection pool (request pool)
    db_pool_size: int = Field(default=10, alias="FG_DB_POOL_SIZE")
    db_max_overflow: int = Field(default=10, alias="FG_DB_MAX_OVERFLOW")
    db_pool_timeout: int = Field(default=10, alias="FG_DB_POOL_TIMEOUT")
    db_pool_recycle: int = Field(default=1800, alias="FG_DB_POOL_RECYCLE")

    # Background pool (bulkhead for LLM tasks)
    bg_db_pool_size: int = Field(default=2, alias="FG_BG_DB_POOL_SIZE")
    bg_db_max_overflow: int = Field(default=3, alias="FG_BG_DB_MAX_OVERFLOW")

    @property
    def database_url(self) -> str:
        if self.focus_groups_database_url:
            return self.focus_groups_database_url
        return (
            f"postgresql+asyncpg://"
            f"{self.focus_groups_db_user}:{self.focus_groups_db_password}"
            f"@{self.focus_groups_db_host}:{self.focus_groups_db_port}"
            f"/{self.focus_groups_db_name}"
        )


settings = Settings()
