"""Tests for the PC-access tools and the approval flow."""

import pytest
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.tools import DeferredToolRequests

from my_agent.agent import build_agent
from my_agent.cli import execute
from my_agent.config import Settings
from my_agent.pc_tools import Sandbox, make_pc_tools


@pytest.fixture
def workspace(tmp_path):
    ws = tmp_path / "workspace"
    ws.mkdir()
    return ws


@pytest.fixture
def tools(workspace):
    return make_pc_tools(Sandbox(workspace=workspace))


def test_write_read_list_roundtrip(tools, workspace):
    assert "Wrote" in tools["write_file"]("notes/todo.txt", "hello world")
    assert tools["read_file"]("notes/todo.txt") == "hello world"
    listing = tools["list_dir"](".")
    assert "[dir]  notes/" in listing
    assert "todo.txt" in tools["list_dir"]("notes")
    assert (workspace / "notes" / "todo.txt").read_text(encoding="utf-8") == "hello world"


def test_write_requires_overwrite_flag(tools):
    tools["write_file"]("a.txt", "one")
    refused = tools["write_file"]("a.txt", "two")
    assert "overwrite=true" in refused
    assert tools["read_file"]("a.txt") == "one"
    assert "Wrote" in tools["write_file"]("a.txt", "two", overwrite=True)
    assert tools["read_file"]("a.txt") == "two"


def test_blocks_paths_outside_workspace(tools, tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("top secret", encoding="utf-8")
    assert "outside the allowed folders" in tools["read_file"]("../secret.txt")
    assert "outside the allowed folders" in tools["read_file"](str(secret))
    assert "outside the allowed folders" in tools["write_file"](str(tmp_path / "evil.txt"), "x")
    assert "outside the allowed folders" in tools["list_dir"](str(tmp_path))
    assert not (tmp_path / "evil.txt").exists()


def test_extra_roots_are_allowed(tmp_path, workspace):
    other = tmp_path / "shared"
    other.mkdir()
    (other / "data.txt").write_text("shared data", encoding="utf-8")
    sandbox = Sandbox(workspace=workspace, extra_roots=[other])
    assert make_pc_tools(sandbox)["read_file"](str(other / "data.txt")) == "shared data"
    # Without the extra root, the same path is rejected.
    plain = make_pc_tools(Sandbox(workspace=workspace))
    assert "outside the allowed folders" in plain["read_file"](str(other / "data.txt"))


def test_read_limits_and_errors(tools):
    tools["write_file"]("big.txt", "abcde" * 100)
    clipped = tools["read_file"]("big.txt", max_chars=10)
    assert clipped.startswith("abcdeabcde\n... [truncated")
    assert "file not found" in tools["read_file"]("missing.txt")
    assert "not a file" in tools["read_file"](".")
    assert "not a directory" in tools["list_dir"]("big.txt")


def test_binary_file_is_refused(tools, workspace):
    (workspace / "image.bin").write_bytes(b"\x89PNG\x00\x01\x02")
    assert "binary" in tools["read_file"]("image.bin")


def test_system_info_mentions_workspace(tools, workspace):
    info = tools["system_info"]()
    assert "OS:" in info
    assert str(workspace.resolve()) in info


def test_run_command_output(tools):
    assert "hi-from-pc" in tools["run_command"]("Write-Output 'hi-from-pc'")
    nonzero = tools["run_command"]("Write-Output 'oops'; exit 3")
    assert nonzero.startswith("Exit code 3")


def test_run_command_timeout_kills(tools):
    out = tools["run_command"]("Start-Sleep -Seconds 10; Write-Output late", timeout=1)
    assert "timed out after 1s" in out


def test_run_command_cwd_is_workspace(tools, workspace):
    out = tools["run_command"]("(Get-Location).Path")
    assert out.strip().lower() == str(workspace.resolve()).lower()


def _scripted_agent(workspace):
    """Agent whose fake model asks to run a shell command that writes a marker file."""
    agent = build_agent(Settings(demo=True), sandbox=Sandbox(workspace=workspace))

    def fake(messages, info: AgentInfo) -> ModelResponse:
        returned = [p for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]
        called = [p for m in messages for p in m.parts if isinstance(p, ToolCallPart)]
        if not called:
            return ModelResponse(
                parts=[
                    ToolCallPart(
                        tool_name="run_command",
                        args={"command": "Set-Content marker.txt ran", "timeout": 15},
                        tool_call_id="call-1",
                    )
                ]
            )
        outcome = returned[0].content if returned else "?"
        return ModelResponse(parts=[TextPart(content=f"done: {outcome}")])

    agent.model = FunctionModel(fake)
    return agent


def test_run_command_pauses_for_approval_then_runs(workspace):
    agent = _scripted_agent(workspace)
    seen = []

    def approve(call):
        seen.append(call.tool_name)
        return True

    result = execute(agent, "make a marker file", ask=approve)
    assert seen == ["run_command"]
    assert (workspace / "marker.txt").read_text(encoding="utf-8").strip() == "ran"
    assert result.output == "done: (no output)"


def test_denied_command_is_not_executed(workspace):
    agent = _scripted_agent(workspace)
    result = execute(agent, "make a marker file", ask=lambda call: False)
    assert not (workspace / "marker.txt").exists()
    assert "denied" in result.output.lower()


def test_without_sandbox_output_is_plain_str():
    agent = build_agent(Settings(demo=True))
    result = agent.run_sync("hello")
    assert isinstance(result.output, str)
    assert not isinstance(result.output, DeferredToolRequests)
