"""Command-line entry point: one-shot prompt or interactive chat."""

import argparse
import json
import sys

from pydantic_ai.tools import DeferredToolRequests, DeferredToolResults

from .agent import PROVIDERS, build_agent
from .config import Settings
from .pc_tools import Sandbox, sandbox_from_settings


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="my-agent", description="A small pydantic-ai agent.")
    parser.add_argument("prompt", nargs="?", help="Single prompt to answer, then exit.")
    parser.add_argument("--demo", action="store_true", help="Run with a fake model (no API key needed).")
    parser.add_argument(
        "--provider",
        help="Backend to use: " + ", ".join(PROVIDERS) + " (default from MODEL_PROVIDER, else gemini).",
    )
    parser.add_argument("--model", help="Override the provider's model name.")
    parser.add_argument("--providers", action="store_true", help="List available providers and exit.")
    parser.add_argument(
        "--pc",
        action="store_true",
        help="Give the agent access to this PC: file tools in the workspace + approved PowerShell.",
    )
    parser.add_argument(
        "--workspace",
        help="Folder for PC file access (default: ./workspace). Implies --pc.",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="With --pc: automatically approve PowerShell commands (no prompt). Use with care.",
    )
    return parser.parse_args(argv)


def list_providers() -> int:
    print(f"{'provider':<12} {'default model':<22} notes")
    for p in PROVIDERS.values():
        print(f"{p.name:<12} {p.default_model:<22} {p.note}")
    print("\nDemo mode: --demo (no key, no network).")
    return 0


def ask_for_approval(call) -> bool:
    """Show a pending shell command and ask the user whether to run it."""
    args = call.args if isinstance(call.args, dict) else {"args": call.args}
    print(f"\n[approval needed] {call.tool_name}")
    for key, value in args.items():
        print(f"  {key}: {value}")
    try:
        answer = input("Run this command? [y/N] ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        print()
        return False
    return answer in {"y", "yes"}


def execute(agent, prompt: str | None, *, history=None, auto_approve: bool = False, ask=None):
    """Run the agent, pausing for user approval whenever a tool requires it."""
    ask = ask or ask_for_approval
    result = agent.run_sync(prompt, message_history=history or [])
    while isinstance(result.output, DeferredToolRequests):
        approvals: dict[str, bool] = {}
        for call in result.output.approvals:
            if isinstance(call.args, dict):
                summary = json.dumps(call.args, ensure_ascii=False)
            else:
                summary = str(call.args)
            approved = True if auto_approve else ask(call)
            approvals[call.tool_call_id] = approved
            status = "approved" if approved else "denied"
            print(f"  -> {call.tool_name} {status}: {summary}")
        result = agent.run_sync(
            None,
            message_history=result.all_messages(),
            deferred_tool_results=DeferredToolResults(approvals=approvals),
        )
    return result


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    if args.providers:
        return list_providers()

    updates: dict = {}
    if args.demo:
        updates["demo"] = True
    if args.provider:
        updates["provider"] = args.provider
    if args.model:
        updates["model_name"] = args.model
    settings = Settings().model_copy(update=updates)

    sandbox: Sandbox | None = None
    if args.pc or args.workspace or settings.pc_access:
        try:
            sandbox = sandbox_from_settings(settings, workspace=args.workspace)
        except OSError as exc:
            print(f"Error: cannot prepare workspace: {exc}", file=sys.stderr)
            return 1

    try:
        agent = build_agent(settings, sandbox=sandbox)
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if sandbox is not None:
        roots = "; ".join(str(r) for r in sandbox.roots())
        print(f"PC access ON. File access: {roots}. PowerShell commands ask for approval.")

    if args.prompt:
        try:
            result = execute(agent, args.prompt, auto_approve=args.yes)
            print(result.output)
        except Exception as exc:  # noqa: BLE001 - show provider/network errors cleanly
            print(f"Error: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 1
        return 0

    label = "demo" if settings.demo else settings.provider
    print(f"my-agent chat (provider: {label}). Type 'exit' or Ctrl+C to quit.")
    history = []
    try:
        while True:
            user_input = input("\nyou> ").strip()
            if user_input.lower() in {"exit", "quit"}:
                break
            if not user_input:
                continue
            try:
                result = execute(
                    agent, user_input, history=history, auto_approve=args.yes
                )
            except Exception as exc:  # noqa: BLE001 - keep the chat loop alive
                print(f"\nerror> {type(exc).__name__}: {exc}")
                continue
            history = result.all_messages()
            print(f"\nagent> {result.output}")
    except (KeyboardInterrupt, EOFError):
        print("\nbye")
    return 0
