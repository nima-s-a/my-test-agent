# my-agent

A small AI agent scaffold built with [pydantic-ai](https://ai.pydantic.dev), managed with [uv](https://docs.astral.sh/uv/).

## Requirements

- uv 0.13+ (`uv --version`)
- Python 3.12 (installed automatically by uv)

## Setup

```powershell
uv sync
Copy-Item .env.example .env   # already done; edit .env to add a key
```

## Free providers (no payment method needed)

Pick one and put its key in `.env`, then set `MODEL_PROVIDER`:

| Provider | Env var | Default model | Free key |
|---|---|---|---|
| `gemini` | `GEMINI_API_KEY` | `gemini-3.1-flash-lite` | https://aistudio.google.com/apikey |
| `groq` | `GROQ_API_KEY` | `openai/gpt-oss-20b` | https://console.groq.com/keys |
| `openrouter` | `OPENROUTER_API_KEY` | `openrouter/free` | https://openrouter.ai/settings/keys |
| `lm_studio` | none (local API) | `local-model` | https://lmstudio.ai/ |
| `demo` | none (scripted) | — | — |

```powershell
# switch provider for a single run
uv run my-agent --provider groq "What is 17 * 3?"

# use a specific model
uv run my-agent --provider openrouter --model "z-ai/glm-5.3:free" "hello"

# fully offline fake model
uv run my-agent --demo "hello"

# use LM Studio's local OpenAI-compatible server
uv run my-agent --provider lm_studio "What is 17 * 3?"

# see all providers
uv run my-agent --providers
```

Paid OpenAI is still supported: `MODEL_PROVIDER=openai` with `OPENAI_API_KEY`.

### LM Studio local API

In LM Studio, load a model and start the local server. The default endpoint is
`http://localhost:1234/v1`. If the server uses a different URL, set
`LM_STUDIO_BASE_URL` in `.env`.

The default model identifier is `local-model`, which LM Studio accepts as an
alias for the loaded model. Use `--model` or `MODEL_NAME` to specify another
model identifier.

## PC access (optional)

Off by default. Enable per run with `--pc`, or permanently with `PC_ACCESS=true` in `.env`.

```powershell
uv run my-agent --pc "List the files in my workspace"
uv run my-agent --pc "Create notes/plan.md with a 3-step plan"
uv run my-agent --pc "How much disk space is free?"
uv run my-agent --pc                      # interactive chat with PC tools
```

Tools the agent gets when PC access is on:

| Tool | What it does | Approval |
|---|---|---|
| `system_info` | OS, CPU, memory, disk space | none |
| `list_dir` | List a directory in the allowed folders | none |
| `read_file` | Read a text file in the allowed folders | none |
| `write_file` | Write a text file (needs `overwrite=true` to replace) | none |
| `run_command` | Run a PowerShell command in the workspace | **asked every time** |

### Safety model

- **File tools are sandboxed** to `./workspace` inside the project (created on first use). Relative paths like `../../Windows` or absolute paths elsewhere are rejected. Add more folders with `PC_ALLOWED_ROOTS=C:\Users\Admin\Documents;C:\dev\notes` in `.env`.
- **Shell commands always pause** and show the exact command: answer `y` to run, anything else denies it, and the model is told it was denied. Use `--yes` to auto-approve (e.g. for scripts) — avoid it with untrusted content.
- **Timeouts and caps**: commands are killed after 30 s (max 120 s), output is clipped at 4,000 chars, reads at 20,000 chars, writes at 200,000 chars.
- Shell commands are full PowerShell with your user rights — the sandbox only limits the file tools. The approval prompt is the real safeguard. Treat text the agent reads from files or the web as untrusted: it could try to talk the agent into a harmful command, which is why you see each command first.

### Options

```powershell
uv run my-agent --pc --workspace D:\scratch "..."   # use another workspace folder
uv run my-agent --pc --yes "..."                     # auto-approve shell commands (careful)
```

```dotenv
# .env
PC_ACCESS=true
PC_WORKSPACE=workspace
PC_ALLOWED_ROOTS=C:\Users\Admin\Documents
```

## Run

```powershell
uv run my-agent "What is 17 * 3? What time is it in Tokyo?"   # one-shot
uv run my-agent                                               # interactive chat
```

## Test & lint

```powershell
uv run pytest
uv run ruff check .
```

## Layout

```
src/my_agent/
  config.py    # Settings loaded from env / .env (pydantic-settings)
  tools.py     # Always-on tools: calculator, current_time
  pc_tools.py  # PC-access tools + workspace sandbox
  agent.py     # Provider presets + builds the pydantic-ai Agent
  cli.py       # CLI entry point, approval loop (one-shot or chat)
tests/
  test_agent.py
  test_pc_tools.py
```

## Add your own tool

```python
# in tools.py
def word_count(text: str) -> int:
    """Count the words in a piece of text."""
    return len(text.split())
```

Then register it in `agent.py`:

```python
agent.tool_plain(word_count)
```

## Notes

- Keep secrets in `.env`; it is already listed in `.gitignore`.
- Free tiers have rate limits; if you hit a 429, wait a moment or switch provider.
