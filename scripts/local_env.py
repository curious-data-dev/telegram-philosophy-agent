"""Shared helpers for operator scripts (no secrets are ever printed)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import NoReturn


def _override_path(env_name: str, default: Path) -> Path:
    """Return an operator-overridable path; empty/unset keeps the local layout."""
    raw = os.environ.get(env_name, "").strip()
    return Path(raw).expanduser() if raw else default


ROOT = Path(__file__).resolve().parents[1]
RUNTIME = _override_path("PHILOSOPHY_RUNTIME", ROOT / "runtime")
HERMES_HOME = _override_path("PHILOSOPHY_HERMES_HOME", RUNTIME / "hermes-home")
HERMES_CHECKOUT = _override_path("PHILOSOPHY_HERMES_CHECKOUT", RUNTIME / "hermes-agent")
HERMES_BIN = HERMES_CHECKOUT / ".hermes" / "bin" / "hermes"
SECRETS_DIR = _override_path("PHILOSOPHY_SECRETS_DIR", RUNTIME / "secrets")
ENV_FILE = HERMES_HOME / ".env"


def eprint(*args: object) -> None:
    print(*args, file=sys.stderr)


def load_env(path: Path | None = None) -> dict[str, str]:
    """Read KEY=VALUE lines from .env into os.environ without overriding existing env."""
    env_path = path or ENV_FILE
    values: dict[str, str] = {}
    if not env_path.is_file():
        return values
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        values[key] = value
    for key, value in values.items():
        os.environ.setdefault(key, value)
    return values


def write_env(values: dict[str, str], path: Path | None = None) -> None:
    """Write .env atomically with mode 600 (existing comments are not preserved)."""
    env_path = path or ENV_FILE
    env_path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Philosophy Advisor runtime environment — mode 600, never commit.",
        "# Created by scripts/configure_local.py. Re-run it to change a value.",
        "",
    ]
    for key in sorted(values):
        lines.append(f"{key}={values[key]}")
    lines.append("")
    tmp = env_path.with_name(env_path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write("\n".join(lines))
    finally:
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
    os.replace(tmp, env_path)
    try:
        os.chmod(env_path, 0o600)
    except OSError:
        pass


def hermes_command() -> list[str]:
    """Return the argv prefix for the project-local Hermes launcher."""
    if HERMES_BIN.is_file():
        return [str(HERMES_BIN)]
    found = shutil.which("hermes")
    if found:
        return [found]
    raise SystemExit(
        "Hermes is not installed. Run scripts/install_hermes.sh first (or check runtime/hermes-agent)."
    )


def run_hermes(args: list[str], *, check: bool = True, capture: bool = True) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["HERMES_HOME"] = str(HERMES_HOME)
    command = [*hermes_command(), *args]
    return subprocess.run(
        command,
        env=env,
        text=True,
        capture_output=capture,
        check=check,
    )


def add_philosophy_to_path() -> None:
    plugin_dir = str(ROOT / "connector" / "philosophy")
    if plugin_dir not in sys.path:
        sys.path.insert(0, plugin_dir)


def ensure_hermes_python(script_file: str) -> None:
    """Re-exec a Google-using script under Hermes's managed Python when needed.

    The connector's Google client libraries are installed into Hermes's own
    environment by the plugin installer, not into the system Python. Operator
    scripts still run with `python3`; if googleapiclient is missing there, this
    transparently restarts the same script with Hermes's Python bootstrap.
    """
    if os.environ.get("PHILOSOPHY_HERMES_PY") == "1":
        return
    try:
        import googleapiclient  # noqa: F401

        return
    except ImportError:
        pass
    if not HERMES_BIN.is_file():
        # Let the caller fail later with a clear configuration message.
        return
    env = dict(os.environ)
    env["HERMES_HOME"] = str(HERMES_HOME)
    env["PHILOSOPHY_HERMES_PY"] = "1"
    try:
        probe = subprocess.run(
            [str(HERMES_BIN), "--print-runtime-command"],
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        argv = json.loads(probe.stdout.strip())
        python_exe = argv[0]
        flags = argv[1:-2]  # keep "-I"; replace the inline launcher code
    except Exception:  # noqa: BLE001 - fall back to system Python error message
        return
    script_path = str(Path(script_file).resolve())
    script_dir = str(Path(script_path).parent)
    code = (
        "import os, sys, runpy\n"
        "os.environ.pop('PYTHONHOME', None)\n"
        "os.environ.pop('PYTHONPATH', None)\n"
        "os.environ.pop('VIRTUAL_ENV', None)\n"
        f"sys.path.insert(0, {str(HERMES_CHECKOUT)!r})\n"
        "sys._hermes_pin_default_home = True\n"
        "import hermes_bootstrap\n"
        f"sys.path.insert(0, {script_dir!r})\n"
        f"sys.argv = [{script_path!r}, *sys.argv[1:]]\n"
        f"runpy.run_path({script_path!r}, run_name='__main__')\n"
    )
    os.execve(python_exe, [python_exe, *flags, "-c", code, *sys.argv[1:]], env)


def die(message: str, code: int = 1) -> NoReturn:
    print(message, file=sys.stderr)
    raise SystemExit(code)
