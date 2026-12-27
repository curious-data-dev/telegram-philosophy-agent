#!/usr/bin/env python3
"""Interactive configuration helper for the Philosophy Advisor.

Run in Terminal and answer the prompts. Secrets are read with hidden input,
never echoed, never stored in shell history. Writes the configured Hermes home
.env with mode 600 and copies the Google key JSON into the configured secrets
directory with mode 600 (defaults: runtime/hermes-home/.env, runtime/secrets/).
"""

from __future__ import annotations

import getpass
import json
import os
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_env import ENV_FILE, HERMES_HOME, RUNTIME, SECRETS_DIR, load_env, write_env  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_KEY_PATH = SECRETS_DIR / "google-service-account.json"
SIBLING_ACCOUNTABILITY_KEY = (
    ROOT.parent / "personal-agent" / "runtime" / "secrets" / "google-service-account.json"
)

PLACEHOLDER_MARKERS = ("REPLACE_ME",)


def _ask(prompt: str) -> str:
    try:
        return input(prompt).strip()
    except EOFError:
        return ""


def _ask_secret(prompt: str, existing: str, *, validate=None) -> str:
    hint = " [press Enter to keep existing]" if existing and not _is_placeholder(existing) else ""
    while True:
        value = getpass.getpass(prompt + hint + ": ").strip()
        if not value and existing and not _is_placeholder(existing):
            return existing
        if not value:
            print("  A value is required.")
            continue
        problem = validate(value) if validate else None
        if problem:
            print(f"  {problem}")
            continue
        return value


def _is_placeholder(value: str | None) -> bool:
    if value is None:
        return True
    text = value.strip()
    return not text or any(marker in text for marker in PLACEHOLDER_MARKERS)


def _validate_telegram_token(value: str) -> str | None:
    if not re.fullmatch(r"\d+:[A-Za-z0-9_-]{20,}", value):
        return "That does not look like a Telegram bot token (expected digits:letters/underscores)."
    return None


def _validate_numeric_id(value: str) -> str | None:
    if not re.fullmatch(r"-?\d{3,}", value):
        return "Enter the numeric ID only (for example 123456789), not a username."
    return None


def _extract_folder_id(value: str) -> str:
    match = re.search(r"/folders/([A-Za-z0-9_-]+)", value)
    if match:
        return match.group(1)
    match = re.search(r"[?&]id=([A-Za-z0-9_-]+)", value)
    if match:
        return match.group(1)
    return value.strip()


def _read_service_account(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not data.get("client_email") or not data.get("private_key"):
        raise ValueError("not a service-account JSON key")
    return data


def main() -> int:
    print("Philosophy Advisor — configuration\n")
    print("This writes secrets directly to local files with owner-only permissions.")
    print("Nothing you type here is shown on screen or saved in shell history.\n")

    env = load_env()

    # 1. DeepSeek key
    print("1) DeepSeek API key")
    print("   Create a dedicated key at https://platform.deepseek.com/api_keys")
    print("   (You may reuse the accountability bot's key or create a separate one.)")
    env["DEEPSEEK_API_KEY"] = _ask_secret(
        "   Paste the DeepSeek API key (hidden)", env.get("DEEPSEEK_API_KEY", "")
    )

    # 2. Telegram
    print("\n2) Telegram bot (a NEW bot, separate from the accountability bot)")
    print("   Create a second bot with @BotFather (/newbot) — do NOT reuse the accountability token.")
    env["TELEGRAM_BOT_TOKEN"] = _ask_secret(
        "   Paste the new Telegram bot token (hidden)",
        env.get("TELEGRAM_BOT_TOKEN", ""),
        validate=_validate_telegram_token,
    )
    print("   Find your numeric Telegram user ID by messaging @userinfobot.")
    while True:
        existing = env.get("TELEGRAM_ALLOWED_USERS", "")
        default_hint = f" [{existing}]" if existing and not _is_placeholder(existing) else ""
        uid = _ask(f"   Your numeric Telegram user ID{default_hint}: ")
        if not uid and existing and not _is_placeholder(existing):
            uid = existing
        problem = _validate_numeric_id(uid)
        if not problem:
            break
        print(f"   {problem}")
    env["TELEGRAM_ALLOWED_USERS"] = uid

    existing_home = env.get("TELEGRAM_HOME_CHANNEL", "")
    default_hint = (
        f" [{existing_home}]" if existing_home and not _is_placeholder(existing_home) else f" [{uid}]"
    )
    home = _ask(
        f"   Home chat ID for this bot (usually your user ID){default_hint}: "
    )
    if not home:
        home = existing_home if existing_home and not _is_placeholder(existing_home) else uid
    problem = _validate_numeric_id(home)
    if problem:
        print(f"   {problem}; using your user ID instead.")
        home = uid
    env["TELEGRAM_HOME_CHANNEL"] = home

    # 3. Google Drive folder
    print("\n3) Google Drive folder with your philosophy documents")
    print("   Paste the shared Drive folder link (https://drive.google.com/drive/folders/...).")
    existing_folder = env.get("PHILOSOPHY_DRIVE_FOLDER_ID", "")
    hint = " [press Enter to keep existing]" if existing_folder and not _is_placeholder(existing_folder) else ""
    while True:
        raw = _ask(f"   Drive folder link or ID{hint}: ")
        if not raw and existing_folder and not _is_placeholder(existing_folder):
            raw = existing_folder
        folder_id = _extract_folder_id(raw)
        if re.fullmatch(r"[A-Za-z0-9_-]{10,}", folder_id):
            break
        print("   That does not look like a Google Drive folder link or ID.")
    env["PHILOSOPHY_DRIVE_FOLDER_ID"] = folder_id

    # 4. Service-account JSON
    print("\n4) Google service-account key file")
    print("   Reuse the accountability bot's service account if you like:")
    if SIBLING_ACCOUNTABILITY_KEY.is_file():
        print(f"     {SIBLING_ACCOUNTABILITY_KEY}")
    else:
        print("     personal-agent/runtime/secrets/google-service-account.json")
    print("   (or drag any downloaded service-account JSON key file into this Terminal).")
    existing_key_path = env.get("PHILOSOPHY_SERVICE_ACCOUNT_FILE", "")
    have_existing_key = DEFAULT_KEY_PATH.is_file() or (
        existing_key_path and Path(existing_key_path).expanduser().is_file()
    )
    hint = " [press Enter to keep existing]" if have_existing_key else ""
    while True:
        raw_path = _ask(f"   Path to the JSON key file{hint}: ").strip().strip("'\"")
        if not raw_path and have_existing_key:
            key_source = Path(existing_key_path or DEFAULT_KEY_PATH).expanduser()
            if not key_source.is_file():
                key_source = DEFAULT_KEY_PATH
            break
        key_source = Path(os.path.expanduser(raw_path))
        if not key_source.is_file():
            print("   File not found. Drag the JSON file into this Terminal window and press Enter.")
            continue
        try:
            _read_service_account(key_source)
            break
        except (ValueError, json.JSONDecodeError, OSError):
            print("   That file is not a valid Google service-account JSON key.")
    try:
        info = _read_service_account(key_source)
    except Exception:  # noqa: BLE001
        print("   Could not read the service-account key. Re-run and provide the JSON file.")
        return 1

    SECRETS_DIR.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(SECRETS_DIR, 0o700)
    except OSError:
        pass
    if key_source.resolve() != DEFAULT_KEY_PATH.resolve():
        shutil.copyfile(key_source, DEFAULT_KEY_PATH)
    os.chmod(DEFAULT_KEY_PATH, 0o600)
    env["PHILOSOPHY_SERVICE_ACCOUNT_FILE"] = str(DEFAULT_KEY_PATH)

    RUNTIME.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(RUNTIME, 0o700)
    except OSError:
        pass
    HERMES_HOME.mkdir(parents=True, exist_ok=True)
    write_env(env)

    print("\nSaved securely:")
    print(f"  - {ENV_FILE} (mode 600)")
    print(f"  - {DEFAULT_KEY_PATH} (mode 600)")
    print("\nGoogle setup checks (one-time):")
    print("  1. Enable the Google Drive API in the same Google Cloud project as the service account.")
    print("  2. Share ONLY your philosophy folder with this service-account email as Viewer:")
    print(f"       {info.get('client_email')}")
    print("  3. Make sure no other Drive folder or Sheet is shared with this account by mistake.")
    print(
        "\nIf you copied the key from Downloads, delete that extra copy after confirming "
        "the folder is shared."
    )
    print("\nNext steps:")
    print("  1. python3 scripts/setup_local.py")
    print("  2. python3 scripts/check_setup.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
