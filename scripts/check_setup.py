#!/usr/bin/env python3
"""Check every local prerequisite without printing any secret values.

Verifies: file permissions, env presence, DeepSeek model list, Telegram bot
token, Google Drive folder access + markdown docs, plugin/SOUL/config, and
Hermes tool lockdown.
Exit code 0 only when there are no FAIL results.
"""

from __future__ import annotations

import json
import os
import stat
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_env import (  # noqa: E402
    ENV_FILE,
    HERMES_HOME,
    add_philosophy_to_path,
    ensure_hermes_python,
    load_env,
    run_hermes,
)

ensure_hermes_python(__file__)
add_philosophy_to_path()
from philosophy_lib.drive_backend import DriveFolderError, GoogleDriveFolderStore  # noqa: E402

RESULTS: list[tuple[str, str, str]] = []


def record(status: str, name: str, detail: str = "") -> None:
    RESULTS.append((status, name, detail))
    marker = {"PASS": "✓", "WARN": "!", "FAIL": "✗"}[status]
    line = f"{marker} {name}"
    if detail:
        line += f" — {detail}"
    print(line)


def _is_placeholder(value: str | None) -> bool:
    return not value or "REPLACE_ME" in value


def check_permissions() -> None:
    if not ENV_FILE.is_file():
        record("FAIL", "runtime environment file", f"missing {ENV_FILE}; run scripts/configure_local.py")
        return
    mode = stat.S_IMODE(ENV_FILE.stat().st_mode)
    if mode & 0o077:
        record("FAIL", ".env permissions", f"mode {mode:o} is too open; run chmod 600 {ENV_FILE}")
    else:
        record("PASS", ".env permissions", f"mode {mode:o}")


def check_env_presence(env: dict[str, str]) -> None:
    required = [
        "DEEPSEEK_API_KEY",
        "TELEGRAM_BOT_TOKEN",
        "TELEGRAM_ALLOWED_USERS",
        "TELEGRAM_HOME_CHANNEL",
        "PHILOSOPHY_DRIVE_FOLDER_ID",
        "PHILOSOPHY_SERVICE_ACCOUNT_FILE",
    ]
    missing = [key for key in required if _is_placeholder(env.get(key))]
    if missing:
        record("FAIL", "required settings", "missing/placeholder: " + ", ".join(missing))
    else:
        record("PASS", "required settings", "all present in .env (values hidden)")
    allowed = env.get("TELEGRAM_ALLOWED_USERS", "")
    if "," in allowed:
        record("WARN", "Telegram allowlist", "multiple users listed; v1 is meant for one owner")


def _http_json(url: str, headers: dict[str, str] | None = None, timeout: int = 20) -> tuple[int, dict | list | None, str]:
    request = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = response.read().decode("utf-8", "replace")
            try:
                return response.status, json.loads(payload), ""
            except json.JSONDecodeError:
                return response.status, None, "response was not JSON"
    except urllib.error.HTTPError as exc:
        return exc.code, None, "HTTP error"
    except Exception as exc:  # noqa: BLE001 - never echo auth headers/URLs
        return 0, None, type(exc).__name__


def check_deepseek(env: dict[str, str]) -> None:
    key = env.get("DEEPSEEK_API_KEY", "")
    if _is_placeholder(key):
        record("FAIL", "DeepSeek API", "no key configured")
        return
    base = env.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1").rstrip("/")
    status, body, error = _http_json(f"{base}/models", {"Authorization": f"Bearer {key}"})
    if status != 200 or not isinstance(body, dict):
        record("FAIL", "DeepSeek API", f"model list failed (HTTP {status or error or 'network'})")
        return
    ids = sorted(str(item.get("id", "")) for item in body.get("data", []) if isinstance(item, dict))
    desired = "deepseek-flash"
    if desired in ids:
        record("PASS", "DeepSeek API", f"key works; {desired} is available")
    else:
        record(
            "FAIL",
            "DeepSeek API",
            f"key works, but '{desired}' is not in the account/model list: {', '.join(ids) or '(none)'}. "
            "Update model.default in config/config.yaml.template and runtime config.yaml.",
        )


def check_telegram(env: dict[str, str]) -> None:
    token = env.get("TELEGRAM_BOT_TOKEN", "")
    if _is_placeholder(token):
        record("FAIL", "Telegram bot", "no token configured")
        return
    status, body, error = _http_json(f"https://api.telegram.org/bot{token}/getMe")
    if status == 200 and isinstance(body, dict) and body.get("ok"):
        username = (body.get("result") or {}).get("username", "")
        record("PASS", "Telegram bot", f"token works for @{username}")
    else:
        record("FAIL", "Telegram bot", f"getMe failed (HTTP {status or error or 'network'})")


def check_google(env: dict[str, str]) -> None:
    key_file = Path(os.path.expanduser(env.get("PHILOSOPHY_SERVICE_ACCOUNT_FILE", "")))
    if _is_placeholder(env.get("PHILOSOPHY_SERVICE_ACCOUNT_FILE", "")) or not key_file.is_file():
        record("FAIL", "Google service-account key", "file missing; run scripts/configure_local.py")
        return
    mode = stat.S_IMODE(key_file.stat().st_mode)
    if mode & 0o077:
        record("FAIL", "Google key permissions", f"mode {mode:o} is too open; run chmod 600 {key_file}")
    else:
        record("PASS", "Google key permissions", f"mode {mode:o}")
    try:
        data = json.loads(key_file.read_text(encoding="utf-8"))
        email = data.get("client_email", "")
        record("PASS", "Google key file", f"service account {email}")
    except Exception:  # noqa: BLE001
        record("FAIL", "Google key file", "not valid JSON")
        return
    folder_id = env.get("PHILOSOPHY_DRIVE_FOLDER_ID", "")
    if _is_placeholder(folder_id):
        record("FAIL", "Google Drive folder", "no folder ID configured")
        return
    try:
        store = GoogleDriveFolderStore(
            folder_id=folder_id,
            service_account_file=str(key_file),
        )
        title = store.folder_title()
        documents = store.list_markdown_documents()
        if documents:
            total_chars = sum(len(doc.get("content", "")) for doc in documents)
            record(
                "PASS",
                "Google Drive folder access",
                f"connected to {title!r}; {len(documents)} markdown document(s), {total_chars} characters",
            )
        else:
            record(
                "WARN",
                "Google Drive folder access",
                f"connected to {title!r}, but no markdown documents were found; add .md files to the folder",
            )
    except DriveFolderError as exc:
        record("FAIL", "Google Drive folder access", str(exc))


def check_local_files() -> None:
    config_target = HERMES_HOME / "config.yaml"
    soul_target = HERMES_HOME / "SOUL.md"
    if not config_target.is_file():
        record("FAIL", "runtime config.yaml", "missing; run scripts/setup_local.py")
    else:
        text = config_target.read_text(encoding="utf-8", errors="replace")
        toolsets_ok = all(
            needle in text
            for needle in ("cli: [philosophy]", "telegram: [philosophy]", "cron: [philosophy]")
        )
        memory_off = all(
            needle in text
            for needle in (
                "memory_enabled: false",
                "user_profile_enabled: false",
                "disabled_toolsets: [memory]",
                "background_review:",
                "enabled: false",
                "curator:",
            )
        )
        if toolsets_ok and memory_off:
            record("PASS", "runtime config.yaml", "philosophy-only toolsets; Hermes memory/profile/review disabled")
        else:
            record(
                "WARN",
                "runtime config.yaml",
                "restricted toolsets or memory disable flags not found; re-run setup_local.py",
            )
        approvals_ok = "approvals:\n  destructive_slash_confirm: false" in text
        if approvals_ok:
            record("PASS", "destructive slash confirmations", "disabled for /new, /reset, /clear and /undo")
        else:
            record("WARN", "destructive slash confirmations", "missing approvals.destructive_slash_confirm=false; re-run setup_local.py")
    if not soul_target.is_file():
        record("FAIL", "runtime SOUL.md", "missing; run scripts/setup_local.py")
    else:
        record("PASS", "runtime SOUL.md", "present")
    plugin_yaml = HERMES_HOME / "plugins" / "philosophy" / "plugin.yaml"
    if plugin_yaml.is_file():
        record("PASS", "philosophy plugin", "installed in runtime Hermes home")
    else:
        record("FAIL", "philosophy plugin", "not installed; run scripts/setup_local.py")


def check_hermes(env: dict[str, str]) -> None:
    try:
        proc = run_hermes(["plugins", "list", "--plain"], check=False)
        output = (proc.stdout or "") + (proc.stderr or "")
        philosophy_lines = [line for line in output.splitlines() if "philosophy" in line.lower()]
        enabled = [line for line in philosophy_lines if "enabled" in line.lower()]
        if enabled:
            record("PASS", "Hermes plugin enablement", "philosophy is enabled")
        elif plugin_present():
            record("WARN", "Hermes plugin enablement", "philosophy found but not shown enabled; run scripts/setup_local.py")
        else:
            record("FAIL", "Hermes plugin enablement", "philosophy plugin not installed")
    except SystemExit as exc:
        record("FAIL", "Hermes installation", str(exc))

    # Verify every runtime surface exposes only the philosophy toolset, never memory.
    for platform_name in ("cli", "telegram", "cron"):
        proc = run_hermes(["tools", "list", "--platform", platform_name], check=False)
        output = (proc.stdout or "") + (proc.stderr or "")
        enabled_lines = [line for line in output.splitlines() if "✓ enabled" in line]
        has_philosophy = any("philosophy" in line.lower() for line in enabled_lines)
        has_memory = any("memory" in line.lower() for line in enabled_lines)
        if has_philosophy and not has_memory:
            record("PASS", f"tool lockdown ({platform_name})", "only philosophy enabled; memory absent")
        else:
            record(
                "FAIL",
                f"tool lockdown ({platform_name})",
                "expected only philosophy enabled and no memory toolset",
            )


def plugin_present() -> bool:
    return (HERMES_HOME / "plugins" / "philosophy" / "plugin.yaml").is_file()


def main() -> int:
    env = load_env()
    print("Philosophy Advisor — setup check (no secret values are shown)\n")
    check_permissions()
    check_env_presence(env)
    check_deepseek(env)
    check_telegram(env)
    check_google(env)
    check_local_files()
    check_hermes(env)
    fails = sum(1 for status, _, _ in RESULTS if status == "FAIL")
    warns = sum(1 for status, _, _ in RESULTS if status == "WARN")
    print(f"\nSummary: {len(RESULTS) - fails - warns} passed, {warns} warnings, {fails} failed.")
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
