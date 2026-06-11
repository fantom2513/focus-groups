from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:32b"
    ollama_temperature: float = 0.8


settings = Settings()
