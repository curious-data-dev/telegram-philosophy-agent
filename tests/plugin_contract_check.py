#!/usr/bin/env python3
"""Hermes SDK contract test for the philosophy plugin (no network).

Run with Hermes's own Python so `hermes_sdk` is importable:
  ./tests/run_plugin_contract_check.sh
Uses Hermes's TestHost tool dispatcher and an in-memory store.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("PROJECT_ROOT") or Path(__file__).resolve().parents[1])
sys.path.insert(0, str(ROOT / "connector" / "philosophy"))

from hermes_sdk import ToolError  # noqa: E402
from hermes_sdk.testing import FakeServices, TestHost  # noqa: E402

PLUGIN_DIR = ROOT / "connector" / "philosophy"


def load_plugin():
    spec = importlib.util.spec_from_file_location(
        "philosophy_plugin",
        PLUGIN_DIR / "__init__.py",
        submodule_search_locations=[str(PLUGIN_DIR)],
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["philosophy_plugin"] = module
    spec.loader.exec_module(module)
    return module


class FakeStore:
    def __init__(self, docs: list[dict]):
        self.docs = docs
        self.fail = False

    def folder_title(self) -> str:
        if self.fail:
            raise drive_error("folder was not found")
        return "Philosophy Folder"

    def list_markdown_documents(self) -> list[dict]:
        if self.fail:
            raise drive_error("folder was not found")
        return self.docs


def drive_error(message: str):
    # Import from the plugin's own module so the class matches production.
    from philosophy_plugin.philosophy_lib.drive_backend import DriveFolderError

    return DriveFolderError(message)


def main() -> int:
    module = load_plugin()
    assert len(module.plugin.tools) == 1, f"expected 1 tool, got {len(module.plugin.tools)}"
    assert [t.name for t in module.plugin.tools] == ["read_philosophy_library"]

    docs = [
        {
            "name": "personal_os.md",
            "path": "personal_os.md",
            "modified": "2026-12-27T10:00:00Z",
            "content": "# Sample Philosophy Guide\n\n## 6. Recovery\n\nOne continuous thread.",
        }
    ]
    store = FakeStore(docs)
    from philosophy_plugin.philosophy_lib.library import PhilosophyLibraryService

    key = ("folder-123456", "/tmp/unused-key.json")
    module._services[key] = PhilosophyLibraryService(store)
    secrets = {
        "PHILOSOPHY_DRIVE_FOLDER_ID": key[0],
        "PHILOSOPHY_SERVICE_ACCOUNT_FILE": key[1],
    }
    session_id = "test-session"

    with TestHost(module.plugin, services=FakeServices(session_id=session_id, secrets=secrets)) as host:
        result = host.call_tool("read_philosophy_library", {})
        assert isinstance(result, dict) and result["ok"], result
        assert result["count"] == 1, result
        assert result["folder"]["name"] == "Philosophy Folder"
        doc = result["documents"][0]
        assert doc["title"] == "Sample Philosophy Guide", doc
        assert "One continuous thread" in doc["content"], doc
        assert "file_id" not in doc

        # Expected Drive failures become ToolError.
        store.fail = True
        module._services[key] = PhilosophyLibraryService(store)
        failed = host.call_tool("read_philosophy_library", {})
        assert isinstance(failed, ToolError) and "folder was not found" in failed.message, failed

        # Unexpected exceptions become a generic ToolError, never crash the model.
        class BoomStore(FakeStore):
            def folder_title(self) -> str:
                raise RuntimeError("boom")

        module._services[key] = PhilosophyLibraryService(BoomStore(docs))
        crashed = host.call_tool("read_philosophy_library", {})
        assert isinstance(crashed, ToolError) and "Unexpected philosophy library error" in crashed.message, crashed

    # Missing profile secret becomes a clear ToolError.
    with TestHost(module.plugin, services=FakeServices(session_id=session_id, secrets={})) as host_missing:
        missing = host_missing.call_tool("read_philosophy_library", {})
        assert isinstance(missing, ToolError) and "PHILOSOPHY_DRIVE_FOLDER_ID is not set" in missing.message, missing

    print("Plugin contract check passed: 1 tool, library formatting, error handling.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
