"""Application settings loaded from the environment / .env file."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Which backend to use: demo | gemini | groq | openrouter | lm_studio | openai
    provider: str = "gemini"

    # Override the provider's default model (optional)
    model_name: str | None = None

    # Use pydantic-ai's TestModel (no API key or network needed)
    demo: bool = False

    # API keys (only the one for the chosen provider is needed)
    gemini_api_key: str | None = None
    groq_api_key: str | None = None
    openrouter_api_key: str | None = None
    openai_api_key: str | None = None

    # Optional custom OpenAI-compatible endpoint
    openai_base_url: str | None = None

    # LM Studio local OpenAI-compatible server
    lm_studio_base_url: str = "http://localhost:1234/v1"

    # PC access (file tools + approved PowerShell). Off unless enabled.
    pc_access: bool = False
    pc_workspace: str = "workspace"
    # Extra folders the file tools may touch, separated by ";"
    pc_allowed_roots: str = ""


def get_settings() -> Settings:
    return Settings()
