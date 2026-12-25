"""Tests for the agent scaffold (no API key or network needed)."""

import pytest
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.openai import OpenAIChatModel

from my_agent.agent import build_agent, build_model
from my_agent.config import Settings
from my_agent.tools import calculator, current_time


def test_calculator():
    assert calculator("2 * (3 + 4)") == "14"
    assert calculator("2 ** 10") == "1024"
    assert calculator("__import__('os')").startswith("Error:")


def test_current_time():
    assert current_time("UTC").endswith("UTC")
    assert current_time("Not/AZone").startswith("Error:")


def test_demo_agent_runs_without_api_key():
    agent = build_agent(Settings(demo=True))
    result = agent.run_sync("hello")
    assert "demo mode" in result.output


def test_agent_calls_tool():
    """Simulate a model that calls the calculator tool, then answers."""

    def fake_model(messages, info: AgentInfo) -> ModelResponse:
        calls = [p for m in messages for p in m.parts if isinstance(p, ToolCallPart)]
        if not calls:
            return ModelResponse(
                parts=[ToolCallPart(tool_name="calculator", args={"expression": "6 * 7"}, tool_call_id="1")]
            )
        return ModelResponse(parts=[TextPart(content="The answer is 42.")])

    agent = build_agent(Settings(demo=True))
    agent.model = FunctionModel(fake_model)  # swap in a scripted model

    result = agent.run_sync("What is 6 * 7?")
    assert result.output == "The answer is 42."
    assert any(isinstance(p, ToolCallPart) for m in result.all_messages() for p in m.parts)


def test_missing_key_message_is_helpful():
    with pytest.raises(RuntimeError, match="GEMINI_API_KEY.*aistudio.google.com"):
        build_model(Settings(provider="gemini", gemini_api_key=None))


def test_unknown_provider():
    with pytest.raises(RuntimeError, match="Unknown provider"):
        build_model(Settings(provider="nope"))


def test_openrouter_uses_free_router():
    model = build_model(Settings(provider="openrouter", openrouter_api_key="test"))
    assert isinstance(model, OpenAIChatModel)
    assert model.model_name == "openrouter/free"


def test_lm_studio_needs_no_key():
    model = build_model(Settings(provider="lm_studio"))
    assert isinstance(model, OpenAIChatModel)
    assert model.model_name == "local-model"
    assert str(model.client.base_url) == "http://localhost:1234/v1/"


def test_gemini_uses_google_model():
    model = build_model(Settings(provider="gemini", gemini_api_key="test"))
    assert type(model).__name__ == "GoogleModel"
