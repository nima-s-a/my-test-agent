"""Tools that let the agent inspect and act on the local PC.

Safety model:
  * File access is confined to an allow-list of directories (the workspace by
    default). Paths outside those roots are rejected.
  * Shell commands run via PowerShell and always require explicit user approval
    (enforced with pydantic-ai's ``requires_approval``).
  * Command output and file reads are size-limited so a huge result cannot
    flood the model context.
"""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

MAX_READ_CHARS = 20_000
MAX_WRITE_CHARS = 200_000
MAX_OUTPUT_CHARS = 4_000
DEFAULT_TIMEOUT = 30
MAX_TIMEOUT = 120


@dataclass
class Sandbox:
    """Directories the agent may touch. The workspace is always allowed."""

    workspace: Path
    extra_roots: list[Path] = field(default_factory=list)

    def roots(self) -> list[Path]:
        return [self.workspace.resolve(), *(p.resolve() for p in self.extra_roots)]

    def resolve(self, path: str) -> Path:
        """Resolve ``path`` (relative to the workspace) and enforce the allow-list."""
        candidate = Path(path).expanduser()
        if not candidate.is_absolute():
            candidate = self.workspace / candidate
        resolved = candidate.resolve()
        normalized = os.path.normcase(str(resolved))
        for root in self.roots():
            root_norm = os.path.normcase(str(root))
            if normalized == root_norm or normalized.startswith(root_norm + os.sep):
                return resolved
        allowed = "; ".join(str(r) for r in self.roots())
        raise ValueError(f"{path!r} is outside the allowed folders ({allowed})")


def _clip(text: str, limit: int = MAX_OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n... [truncated, {len(text) - limit} more characters]"


def _memory_gb() -> tuple[float, float] | None:
    """Return (total_gb, available_gb) of physical memory on Windows."""
    if platform.system() != "Windows":
        return None
    try:
        import ctypes

        class _MemStatus(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        status = _MemStatus()
        status.dwLength = ctypes.sizeof(_MemStatus)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return None
        return status.ullTotalPhys / 1024**3, status.ullAvailPhys / 1024**3
    except Exception:  # noqa: BLE001 - best-effort info only
        return None


def make_pc_tools(sandbox: Sandbox) -> dict[str, Callable[..., str]]:
    """Build the PC-access tools bound to ``sandbox``."""
    sandbox.workspace.mkdir(parents=True, exist_ok=True)
    workspace = sandbox.workspace.resolve()

    def system_info() -> str:
        """Return basic information about this computer: OS, CPU, memory and disk space."""
        lines = [
            f"OS: {platform.system()} {platform.release()} ({platform.version()})",
            f"Machine: {platform.machine()}",
            f"CPU: {platform.processor() or 'unknown'} ({os.cpu_count()} logical cores)",
        ]
        memory = _memory_gb()
        if memory:
            total, available = memory
            lines.append(f"Memory: {available:.1f} GB free of {total:.1f} GB")
        usage = shutil.disk_usage(workspace)
        lines.append(
            f"Disk ({workspace.anchor}): {usage.free / 1024**3:.1f} GB free of {usage.total / 1024**3:.1f} GB"
        )
        lines.append(f"Workspace: {workspace}")
        return "\n".join(lines)

    def list_dir(path: str = ".") -> str:
        """List the files and folders in a directory inside the allowed folders.

        Args:
            path: Directory to list, relative to the workspace (default ".").
        """
        try:
            target = sandbox.resolve(path)
        except ValueError as exc:
            return f"Error: {exc}"
        if not target.exists():
            return f"Error: no such directory: {path}"
        if not target.is_dir():
            return f"Error: not a directory: {path}"
        entries = sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
        if not entries:
            return f"{target} is empty."
        rows = []
        for entry in entries:
            if entry.is_dir():
                rows.append(f"[dir]  {entry.name}/")
            else:
                try:
                    size = entry.stat().st_size
                except OSError:
                    size = 0
                rows.append(f"[file] {entry.name}  ({size} B)")
        return _clip("\n".join(rows), MAX_READ_CHARS)

    def read_file(path: str, max_chars: int = MAX_READ_CHARS) -> str:
        """Read a text file inside the allowed folders and return its contents.

        Args:
            path: File to read, relative to the workspace.
            max_chars: Maximum number of characters to return (default 20000).
        """
        try:
            target = sandbox.resolve(path)
        except ValueError as exc:
            return f"Error: {exc}"
        if not target.exists():
            return f"Error: file not found: {path}"
        if not target.is_file():
            return f"Error: not a file: {path}"
        try:
            data = target.read_bytes()
        except OSError as exc:
            return f"Error: cannot read {path}: {exc}"
        if b"\x00" in data[:1024]:
            return f"Error: {path} looks like a binary file ({len(data)} bytes)."
        text = data.decode("utf-8", errors="replace")
        limit = max(1, min(int(max_chars), MAX_READ_CHARS))
        return _clip(text, limit)

    def write_file(path: str, content: str, overwrite: bool = False) -> str:
        """Create or overwrite a text file inside the allowed folders.

        Args:
            path: File to write, relative to the workspace.
            content: Full text content of the file.
            overwrite: Must be true to replace an existing file (default false).
        """
        try:
            target = sandbox.resolve(path)
        except ValueError as exc:
            return f"Error: {exc}"
        if len(content) > MAX_WRITE_CHARS:
            return f"Error: content is too large ({len(content)} chars, max {MAX_WRITE_CHARS})."
        if target.exists() and target.is_dir():
            return f"Error: {path} is a directory."
        if target.exists() and not overwrite:
            return (
                f"Error: {path} already exists. Pass overwrite=true to replace it "
                "(read it first if you need its current contents)."
            )
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        except OSError as exc:
            return f"Error: cannot write {path}: {exc}"
        return f"Wrote {len(content)} characters to {target}"

    def run_command(command: str, timeout: int = DEFAULT_TIMEOUT) -> str:
        """Run a PowerShell command on this PC and return its output.

        The command starts in the agent workspace. Use it for things the file
        tools cannot do, e.g. running Python scripts, git, or inspecting
        processes. Each command is shown to the user for approval before it runs.

        Args:
            command: PowerShell command to execute.
            timeout: Seconds before the command is killed (default 30, max 120).
        """
        timeout = max(1, min(int(timeout), MAX_TIMEOUT))
        wrapped = (
            "try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}; " + command
        )
        try:
            proc = subprocess.Popen(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", wrapped],
                cwd=str(workspace),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
        except OSError as exc:
            return f"Error: could not start PowerShell: {exc}"
        try:
            out, _ = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True,
                check=False,
            )
            try:
                out, _ = proc.communicate(timeout=5)
            except Exception:  # noqa: BLE001
                out = ""
            return f"Error: command timed out after {timeout}s and was killed.\n{_clip(out)}"
        body = _clip(out.strip())
        if proc.returncode != 0:
            return f"Exit code {proc.returncode}\n{body}".strip()
        return body or "(no output)"

    return {
        "system_info": system_info,
        "list_dir": list_dir,
        "read_file": read_file,
        "write_file": write_file,
        "run_command": run_command,
    }


def sandbox_from_settings(settings, workspace: str | None = None) -> Sandbox:
    """Create the sandbox from settings, optionally overriding the workspace."""
    raw = workspace or settings.pc_workspace
    ws = Path(raw).expanduser()
    if not ws.is_absolute():
        ws = Path.cwd() / ws
    extra = [
        Path(part.strip()).expanduser()
        for part in settings.pc_allowed_roots.split(";")
        if part.strip()
    ]
    return Sandbox(workspace=ws.resolve(), extra_roots=extra)
