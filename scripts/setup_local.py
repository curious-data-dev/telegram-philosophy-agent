#!/usr/bin/env python3
"""Apply the project's Hermes configuration, SOUL.md, and philosophy plugin.

Idempotent: safe to re-run. Backs up a differing runtime config.yaml before
replacing it. Does not print or modify secret values.
"""

from __future__ import annotations

import os
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_env import ENV_FILE, HERMES_HOME, ROOT, RUNTIME, load_env, run_hermes  # noqa: E402


def _indent_of(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _block_end(lines: list[str], start: int, indent: int) -> int:
    """Index after a YAML block beginning at `start` at `indent` (children are deeper)."""
    end = start + 1
    while end < len(lines):
        if not lines[end].strip():
            break
        if _indent_of(lines[end]) <= indent:
            break
        end += 1
    return end


def _capture_yaml_block(lines: list[str], start: int, indent: int) -> list[str]:
    """Capture a YAML block starting at `start` plus following more-indented lines."""
    return lines[start : _block_end(lines, start, indent)]


def _telegram_section_bounds(lines: list[str]) -> tuple[int, int] | None:
    """Return (header_index, end_index) for platforms.telegram in a YAML line list."""
    in_platforms = False
    for index, line in enumerate(lines):
        if re.match(r"^platforms:\s*$", line):
            in_platforms = True
            continue
        if in_platforms and line.strip() and not line[0].isspace():
            in_platforms = False
        if in_platforms and re.match(r"^  telegram:\s*$", line):
            start = index
            end = start + 1
            cursor = start + 1
            while cursor < len(lines):
                candidate = lines[cursor]
                if candidate.strip():
                    if _indent_of(candidate) <= 2:
                        break
                    end = cursor + 1
                cursor += 1
            return start, end
    return None


def _merge_runtime_config(template: str, existing: str) -> str:
    """Keep runtime-written state that is not part of the template."""
    template_lines = template.splitlines()
    existing_lines = existing.splitlines()

    # 1) Capture Telegram home channel / enabled from the existing file.
    captured: dict[str, list[str]] = {}
    in_platforms = False
    in_telegram = False
    for index, line in enumerate(existing_lines):
        if re.match(r"^platforms:\s*$", line):
            in_platforms = True
            in_telegram = False
            continue
        if in_platforms and line.strip() and not line[0].isspace():
            in_platforms = False
            in_telegram = False
        if in_platforms and re.match(r"^  telegram:\s*$", line):
            in_telegram = True
            continue
        if in_telegram:
            if line.strip() and not line.startswith("    "):
                in_telegram = False
                continue
            match = re.match(r"^    (enabled|home_channel):", line)
            if match:
                captured[match.group(1)] = _capture_yaml_block(existing_lines, index, 4)

    if captured:
        bounds = _telegram_section_bounds(template_lines)
        if bounds is not None:
            start, end = bounds
            kept_body: list[str] = []
            cursor = start + 1
            while cursor < end:
                line = template_lines[cursor]
                match = re.match(r"^    (enabled|home_channel):", line)
                if match and match.group(1) in captured:
                    cursor = _block_end(template_lines, cursor, 4)
                    continue
                kept_body.append(line)
                cursor += 1
            inserted: list[str] = []
            for key in ("enabled", "home_channel"):
                if key in captured:
                    inserted.extend(captured[key])
            template_lines = (
                template_lines[: start + 1]
                + kept_body
                + inserted
                + template_lines[end:]
            )

    # 2) Preserve top-level _default_plugins_installed if the template lacks it.
    if not any(line.startswith("_default_plugins_installed:") for line in template_lines):
        for index, line in enumerate(existing_lines):
            if line.startswith("_default_plugins_installed:"):
                if template_lines and template_lines[-1].strip():
                    template_lines.append("")
                template_lines.extend(_capture_yaml_block(existing_lines, index, 0))
                break

    return "\n".join(template_lines) + "\n"


def _display_path(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def _copy_with_backup(source: Path, target: Path, label: str) -> None:
    content = source.read_text(encoding="utf-8")
    if target.is_file():
        existing = target.read_text(encoding="utf-8", errors="replace")
        if label == "config.yaml":
            content = _merge_runtime_config(content, existing)
        if existing == content:
            print(f"= {label} already up to date")
            return
        backup_dir = RUNTIME / "backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = backup_dir / f"{target.name}.{stamp}.bak"
        shutil.copy2(target, backup)
        print(f"~ {label} differs; backed up old file to {_display_path(backup)}")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    print(f"✓ wrote {label} -> {_display_path(target)}")


def _ensure_env_file() -> None:
    """Create .env if missing and add any missing project keys without touching existing values."""
    template = ROOT / "config" / "hermes.env.template"
    ENV_FILE.parent.mkdir(parents=True, exist_ok=True)
    template_lines = template.read_text(encoding="utf-8").splitlines()
    template_keys = []
    for line in template_lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            template_keys.append(stripped.partition("=")[0].strip())

    if not ENV_FILE.is_file():
        shutil.copyfile(template, ENV_FILE)
        print(f"! created {_display_path(ENV_FILE)} from template — run scripts/configure_local.py to fill it")
    else:
        existing_text = ENV_FILE.read_text(encoding="utf-8", errors="replace")
        existing_keys = set()
        for line in existing_text.splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith("#") and "=" in stripped:
                existing_keys.add(stripped.partition("=")[0].strip())
        missing_keys = [key for key in template_keys if key not in existing_keys]
        if missing_keys:
            append_lines = ["", "# --- Philosophy Advisor settings (added by scripts/setup_local.py) ---"]
            for line in template_lines:
                stripped = line.strip()
                if stripped and not stripped.startswith("#") and "=" in stripped:
                    key = stripped.partition("=")[0].strip()
                    if key in missing_keys:
                        append_lines.append(f"{key}{stripped[len(key):]}")
            with open(ENV_FILE, "a", encoding="utf-8") as handle:
                handle.write("\n" + "\n".join(append_lines) + "\n")
            print(f"! added missing project keys to {_display_path(ENV_FILE)} — run scripts/configure_local.py")
    os.chmod(ENV_FILE, 0o600)
    try:
        os.chmod(ENV_FILE.parent, 0o700)
    except OSError:
        pass


def _install_plugin() -> None:
    env_text = ENV_FILE.read_text(encoding="utf-8", errors="replace")
    if "REPLACE_ME" in env_text:
        print("! .env still has placeholders; install/runtime checks may fail until scripts/configure_local.py is run")
    identifier = f"file://{ROOT}#connector/philosophy"
    print(f"→ installing philosophy plugin from {identifier}")
    proc = run_hermes(
        ["plugins", "install", identifier, "--force", "--yes-deps", "--enable"],
        check=False,
    )
    output = ((proc.stdout or "") + (proc.stderr or "")).strip()
    if proc.returncode != 0:
        print(output)
        raise SystemExit("Plugin installation failed.")
    if "philosophy" not in output.lower():
        print(output)
    # The installer clones committed files; overlay this workspace's current source.
    shutil.copytree(
        ROOT / "connector" / "philosophy",
        HERMES_HOME / "plugins" / "philosophy",
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    print("✓ philosophy plugin installed and enabled from current workspace")
    validation = run_hermes(
        ["plugins", "validate", str(HERMES_HOME / "plugins" / "philosophy"), "--require-sdk"],
        check=False,
    )
    if validation.returncode == 0:
        print("✓ philosophy plugin validation passed")
    else:
        print((validation.stdout or "") + (validation.stderr or ""))
        raise SystemExit("Installed plugin failed validation.")


def main() -> int:
    print("Philosophy Advisor — local Hermes setup\n")
    RUNTIME.mkdir(parents=True, exist_ok=True)
    HERMES_HOME.mkdir(parents=True, exist_ok=True)
    for path in (RUNTIME, HERMES_HOME):
        try:
            os.chmod(path, 0o700)
        except OSError:
            pass
    _ensure_env_file()
    _copy_with_backup(ROOT / "config" / "config.yaml.template", HERMES_HOME / "config.yaml", "config.yaml")
    _copy_with_backup(ROOT / "config" / "SOUL.md", HERMES_HOME / "SOUL.md", "SOUL.md")
    _install_plugin()

    env = load_env()
    placeholders = [key for key, value in env.items() if "REPLACE_ME" in value]
    print("\nNext steps:")
    if placeholders:
        print("  1. python3 scripts/configure_local.py   (fill in secrets/IDs securely)")
    else:
        print("  1. configuration values are present")
    print("  2. python3 scripts/check_setup.py       (verify DeepSeek, Telegram, Drive, Hermes)")
    print("  3. ./scripts/hermes-local gateway run   (start this bot's Telegram gateway)")
    print("  4. In Telegram, send /sethome to the philosophy bot, then ask it a question")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
