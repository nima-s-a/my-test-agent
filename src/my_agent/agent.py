"""Builds the pydantic-ai agent used by the CLI.

Supports several backends, most of them free:

    gemini      Google AI Studio free tier (no card required)
    groq        Groq free tier (no card required)
    openrouter  OpenRouter free models (no card required)
    lm_studio   LM Studio local OpenAI-compatible server
    openai      paid OpenAI API
    demo        scripted fake model (no network at all)
"""

from dataclasses import dataclass

from pydantic_ai import Agent
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.models.test import TestModel
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.tools import DeferredToolRequests

from .config import Settings, get_settings
from .pc_tools import Sandbox, make_pc_tools
from .tools import calculator, current_time

INSTRUCTIONS = (
    "You are a concise, helpful assistant. "
    "Use the available tools whenever they help you give a correct answer."
)


@dataclass(frozen=True)
class Provider:
    name: str
    kind: str  # "google" | "openai-compat" | "lm-studio" | "demo"
    default_model: str
    key_setting: str | None = None
    base_url: str | None = None
    signup_url: str = ""
    note: str = ""


PROVIDERS: dict[str, Provider] = {
    "gemini": Provider(
        name="gemini",
        kind="google",
        default_model="gemini-3.1-flash-lite",
        key_setting="gemini_api_key",
        signup_url="https://aistudio.google.com/apikey",
        note="Google AI Studio free tier, no card required",
    ),
    "groq": Provider(
        name="groq",
        kind="openai-compat",
        default_model="openai/gpt-oss-20b",
        key_setting="groq_api_key",
        base_url="https://api.groq.com/openai/v1",
        signup_url="https://console.groq.com/keys",
        note="Groq free tier, fast, no card required",
    ),
    "openrouter": Provider(
        name="openrouter",
        kind="openai-compat",
        default_model="openrouter/free",
        key_setting="openrouter_api_key",
        base_url="https://openrouter.ai/api/v1",
        signup_url="https://openrouter.ai/settings/keys",
        note="OpenRouter free-models router, no card required",
    ),
    "lm_studio": Provider(
        name="lm_studio",
        kind="lm-studio",
        default_model="local-model",
        signup_url="https://lmstudio.ai/",
        note="LM Studio local OpenAI-compatible server",
    ),
    "openai": Provider(
        name="openai",
        kind="openai-compat",
        default_model="gpt-4o-mini",
        key_setting="openai_api_key",
        signup_url="https://platform.openai.com/api-keys",
        note="Paid OpenAI API",
    ),
}


def _get_key(settings: Settings, provider: Provider) -> str | None:
    if provider.key_setting is None:
        return None
    return getattr(settings, provider.key_setting, None) or None


def build_model(settings: Settings):
    """Return a chat model for the configured provider."""
    if settings.demo:
        return TestModel(
            custom_output_text="(demo mode) The agent scaffold is working. "
            "Set a provider API key in .env for real answers."
        )

    name = settings.provider.strip().lower()
    if name not in PROVIDERS:
        choices = ", ".join(PROVIDERS)
        raise RuntimeError(f"Unknown provider {settings.provider!r}. Choose one of: {choices}.")

    provider = PROVIDERS[name]
    model_name = settings.model_name or provider.default_model

    if provider.kind == "lm-studio":
        return OpenAIChatModel(
            model_name,
            provider=OpenAIProvider(
                api_key="lm-studio",
                base_url=settings.lm_studio_base_url,
            ),
        )

    api_key = _get_key(settings, provider)
    if not api_key:
        env_var = provider.key_setting.upper() if provider.key_setting else ""
        hint = f" — free key at {provider.signup_url}" if provider.signup_url else ""
        raise RuntimeError(
            f"{env_var} is not set for provider {name!r}. "
            f"Add it to .env{hint}. Or run with --demo."
        )

    if provider.kind == "google":
        from pydantic_ai.models.google import GoogleModel
        from pydantic_ai.providers.google import GoogleProvider

        return GoogleModel(model_name, provider=GoogleProvider(api_key=api_key))

    base_url = settings.openai_base_url or provider.base_url
    return OpenAIChatModel(
        model_name,
        provider=OpenAIProvider(api_key=api_key, base_url=base_url),
    )


def build_agent(settings: Settings | None = None, sandbox: Sandbox | None = None) -> Agent:
    """Create the agent with its tools registered.

    When ``sandbox`` is given, PC-access tools are added: file tools confined to
    the sandbox, system info, and a PowerShell tool that requires user approval.
    """
    settings = settings or get_settings()
    output_type: type | list = str
    if sandbox is not None:
        output_type = [str, DeferredToolRequests]
    agent: Agent = Agent(
        build_model(settings),
        instructions=INSTRUCTIONS,
        name="my_agent",
        output_type=output_type,
    )
    agent.tool_plain(calculator)
    agent.tool_plain(current_time)
    if sandbox is not None:
        for name, tool in make_pc_tools(sandbox).items():
            # Shell commands always pause for explicit user approval.
            agent.tool_plain(tool, requires_approval=(name == "run_command"))
    return agent
