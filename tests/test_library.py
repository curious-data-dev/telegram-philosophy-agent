"""Unit tests for the philosophy library formatting service (no network)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "connector" / "philosophy"))

from philosophy_lib.drive_backend import DriveFolderError  # noqa: E402
from philosophy_lib.library import PhilosophyError, PhilosophyLibraryService  # noqa: E402


class FakeStore:
    def __init__(self, title: str = "Philosophy", docs: list[dict] | None = None, fail: Exception | None = None):
        self.title = title
        self.docs = docs or []
        self.fail = fail

    def folder_title(self) -> str:
        if self.fail:
            raise self.fail
        return self.title

    def list_markdown_documents(self) -> list[dict]:
        if self.fail:
            raise self.fail
        return self.docs


class LibraryServiceTests(unittest.TestCase):
    def test_formats_documents_with_h1_title_and_exposes_no_file_id(self) -> None:
        docs = [
            {
                "file_id": "secret-id",
                "name": "personal_os.md",
                "path": "personal_os.md",
                "modified": "2026-12-27T10:00:00Z",
                "content": "# Sample Philosophy Guide\n\nBody text.",
            },
            {
                "name": "notes/management.md",
                "path": "notes/management.md",
                "modified": None,
                "content": "## Section only\n\nNo h1 here.",
            },
        ]
        service = PhilosophyLibraryService(FakeStore("My Philosophy", docs))
        result = service.read_library()
        self.assertTrue(result["ok"])
        self.assertEqual(result["folder"], {"name": "My Philosophy"})
        self.assertEqual(result["count"], 2)
        first, second = result["documents"]
        self.assertEqual(first["title"], "Sample Philosophy Guide")
        self.assertEqual(first["file_name"], "personal_os.md")
        self.assertEqual(first["path"], "personal_os.md")
        self.assertEqual(first["modified"], "2026-12-27T10:00:00Z")
        self.assertEqual(first["characters"], len(docs[0]["content"]))
        self.assertNotIn("file_id", first)
        self.assertNotIn("secret-id", str(result))
        self.assertEqual(second["title"], "notes management")
        self.assertEqual(second["path"], "notes/management.md")

    def test_empty_library_has_note(self) -> None:
        result = PhilosophyLibraryService(FakeStore("Empty", [])).read_library()
        self.assertEqual(result["count"], 0)
        self.assertEqual(result["documents"], [])
        self.assertIn("No markdown documents", result["note"])

    def test_drive_failure_becomes_philosophy_error(self) -> None:
        service = PhilosophyLibraryService(FakeStore(fail=DriveFolderError("folder not shared")))
        with self.assertRaises(PhilosophyError) as ctx:
            service.read_library()
        self.assertIn("folder not shared", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
