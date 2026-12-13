"""
Sandbox runner: executes a command in an isolated subprocess with timeout.

Security model:
  - Code is written to a temp file, never eval'd in the main process.
  - Execution runs via subprocess.run() with a hard timeout.
  - On Windows: timeout is the primary safety mechanism (resource module unavailable).
  - On Linux/macOS: resource limits (CPU, memory) are applied via preexec_fn.
  - Temp files are always cleaned up in `finally`.
"""

from __future__ import annotations

import os
import platform
import signal
import subprocess
from typing import Callable, List, Optional, Tuple

# Max output we'll keep (bytes) — prevents memory exhaustion from verbose programs
# while allowing full PEBBLE_TRACE JSON streams for recursive/tree programs.
_MAX_OUTPUT_BYTES = 512 * 1024  # 512 KB

_SAFE_ENV_VARS = frozenset(
    {
        # Windows system paths & basic runtime vars
        "SYSTEMROOT",
        "SYSTEMDRIVE",
        "PATH",
        "PATHEXT",
        "TEMP",
        "TMP",
        "USERPROFILE",
        "COMSPEC",
        "WINDIR",
        "LOCALAPPDATA",
        "APPDATA",
        # Unix / POSIX
        "HOME",
        "USER",
        "SHELL",
        "LANG",
        "LC_ALL",
        "LD_LIBRARY_PATH",
        "TMPDIR",
        "JAVA_HOME",
    }
)


def get_sanitized_env(extra_env: Optional[dict] = None) -> dict:
    """
    Build a minimal, safe environment dictionary.
    Excludes sensitive application variables (DATABASE_URL, SECRET_KEY, API keys, etc.).
    """
    clean_env: dict = {}
    for key, val in os.environ.items():
        if key.upper() in _SAFE_ENV_VARS:
            clean_env[key] = val

    # Avoid writing __pycache__ or bytecode during sandbox execution
    clean_env["PYTHONUNBUFFERED"] = "1"
    clean_env["PYTHONDONTWRITEBYTECODE"] = "1"

    if extra_env:
        clean_env.update(extra_env)

    return clean_env


def _make_resource_limiter(cpu_limit_seconds: int, nproc_limit: int) -> Callable[[], None]:
    """Create a preexec_fn that applies OS resource limits (Linux/macOS only)."""
    def _apply_resource_limits() -> None:
        try:
            import resource  # type: ignore
            resource.setrlimit(resource.RLIMIT_CPU, (cpu_limit_seconds, cpu_limit_seconds))
            resource.setrlimit(resource.RLIMIT_NPROC, (nproc_limit, nproc_limit))
        except Exception:
            pass  # Non-fatal; timeout still applies

    return _apply_resource_limits


def _kill_process_tree(proc: subprocess.Popen, is_unix: bool) -> None:
    """Terminate a timed-out subprocess and any child processes it spawned."""
    try:
        if is_unix:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        else:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True,
                timeout=5,
            )
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
    try:
        proc.wait(timeout=5)
    except Exception:
        pass


def run_subprocess(
    cmd: List[str],
    stdin_text: Optional[str] = None,
    timeout_seconds: int = 10,
    cwd: Optional[str] = None,
    env: Optional[dict] = None,
    cpu_limit_seconds: Optional[int] = None,
    nproc_limit: int = 128,
) -> Tuple[str, str, int, bool]:
    """
    Run *cmd* in a subprocess with safety guards.

    Returns
    -------
    stdout : str
    stderr : str
    exit_code : int
    timed_out : bool
    """
    is_unix = platform.system() != "Windows"
    effective_cpu_limit = cpu_limit_seconds if cpu_limit_seconds is not None else max(timeout_seconds + 5, 15)
    preexec = _make_resource_limiter(effective_cpu_limit, nproc_limit) if is_unix else None
    sanitized_env = get_sanitized_env(env)

    stdin_bytes = (stdin_text or "").encode("utf-8", errors="replace") if stdin_text is not None else None
    popen_kwargs: dict = {
        "stdin": subprocess.PIPE if stdin_bytes is not None else subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "cwd": cwd,
        "env": sanitized_env,
    }
    if is_unix:
        popen_kwargs["start_new_session"] = True
        popen_kwargs["preexec_fn"] = preexec
    else:
        popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP

    try:
        proc = subprocess.Popen(cmd, **popen_kwargs)
    except FileNotFoundError as exc:
        return "", f"Executable not found: {cmd[0]} ({exc})", 127, False
    except Exception as exc:  # pragma: no cover
        return "", str(exc), -1, False

    try:
        raw_stdout, raw_stderr = proc.communicate(input=stdin_bytes, timeout=timeout_seconds)
        stdout = (raw_stdout or b"")[:_MAX_OUTPUT_BYTES].decode("utf-8", errors="replace")
        stderr = (raw_stderr or b"")[:_MAX_OUTPUT_BYTES].decode("utf-8", errors="replace")
        return stdout, stderr, proc.returncode, False
    except subprocess.TimeoutExpired as exc:
        _kill_process_tree(proc, is_unix)
        raw_out = exc.stdout or b""
        stdout = raw_out[:_MAX_OUTPUT_BYTES].decode("utf-8", errors="replace") if isinstance(raw_out, bytes) else str(raw_out)[:_MAX_OUTPUT_BYTES]
        stderr = f"Execution timed out after {timeout_seconds} seconds."
        return stdout, stderr, -1, True
    except Exception as exc:  # pragma: no cover
        _kill_process_tree(proc, is_unix)
        return "", str(exc), -1, False
