from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class CopilotSettings(BaseSettings):
    ollama_api_key: str = ""
    ollama_base_url: str = "http://127.0.0.1:11434/api"
    ollama_model: str = "qwen2.5:3b"
    ollama_timeout_seconds: float = 90.0
    copilot_max_message_chars: int = 6000
    copilot_max_history_messages: int = 12
    copilot_max_context_chars: int = 12000

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> CopilotSettings:
    return CopilotSettings()
