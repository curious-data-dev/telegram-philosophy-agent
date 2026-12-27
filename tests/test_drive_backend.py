"""Unit tests for the Drive folder traversal logic (no network, no Google SDK)."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "connector" / "philosophy"))

import philosophy_lib.drive_backend as drive_backend  # noqa: E402
from philosophy_lib.drive_backend import DriveFolderError, GoogleDriveFolderStore  # noqa: E402


class DriveBackendTests(unittest.TestCase):
    def make_store(self) -> GoogleDriveFolderStore:
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
            handle.write('{"client_email":"x@example.com","private_key":"k"}')
            key_path = handle.name
        self.addCleanup(lambda: Path(key_path).unlink(missing_ok=True))
        return GoogleDriveFolderStore("folder_abc123", key_path)

    def test_reads_markdown_and_google_docs_recursively_and_skips_others(self) -> None:
        store = self.make_store()
        children = {
            "folder_abc123": [
                {"id": "f2", "name": "sub", "mimeType": drive_backend.FOLDER_MIME},
                {"id": "f3", "name": "image.png", "mimeType": "image/png"},
                {"id": "f4", "name": "b.md", "mimeType": "text/markdown"},
                {"id": "f5", "name": ".hidden.md", "mimeType": "text/markdown"},
            ],
            "f2": [
                {"id": "f6", "name": "a.markdown", "mimeType": "text/plain"},
                {"id": "f7", "name": "gdoc", "mimeType": drive_backend.GOOGLE_DOC_MIME},
            ],
        }
        contents = {"f4": "B body", "f6": "A body", "f7": "# Doc\nG body"}
        store._list_children = lambda folder_id: children.get(folder_id, [])
        store._download_text = lambda file_id: contents[file_id]
        store._export_google_doc = lambda file_id: contents[file_id]

        docs = store.list_markdown_documents()
        self.assertEqual([doc["path"] for doc in docs], ["b.md", "sub/a.markdown", "sub/gdoc"])
        self.assertEqual(docs[2]["content"], "# Doc\nG body")
        self.assertEqual(docs[1]["name"], "a.markdown")

    def test_too_large_folder_raises_clear_error(self) -> None:
        store = self.make_store()
        big = "x" * 200_000
        store._list_children = lambda folder_id: [
            {"id": "f1", "name": f"doc{i}.md", "mimeType": "text/markdown"} for i in range(3)
        ] if folder_id == "folder_abc123" else []
        store._download_text = lambda file_id: big
        with self.assertRaises(DriveFolderError) as ctx:
            store.list_markdown_documents()
        self.assertIn("too large to load in full", str(ctx.exception))

    def test_invalid_folder_id_rejected(self) -> None:
        with tempfile.NamedTemporaryFile("w", suffix=".json") as handle:
            handle.write("{}")
            with self.assertRaises(DriveFolderError):
                GoogleDriveFolderStore("bad id!", handle.name)
            with self.assertRaises(DriveFolderError):
                GoogleDriveFolderStore("folder_abc123", "/no/such/key.json")


if __name__ == "__main__":
    unittest.main()
