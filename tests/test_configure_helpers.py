"""Unit tests for configure_local.py parsing helpers (no network)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from configure_local import _extract_folder_id  # noqa: E402


FAKE_FOLDER_ID = "ExampleFolderIdForTests_1234567890"


class FolderIdTests(unittest.TestCase):
    def test_extracts_id_from_shared_folder_link(self) -> None:
        link = (
            "https://drive.google.com/drive/folders/"
            f"{FAKE_FOLDER_ID}?usp=share_link"
        )
        self.assertEqual(_extract_folder_id(link), FAKE_FOLDER_ID)

    def test_accepts_raw_id_and_id_query_param(self) -> None:
        self.assertEqual(_extract_folder_id(FAKE_FOLDER_ID), FAKE_FOLDER_ID)
        self.assertEqual(
            _extract_folder_id(f"https://drive.google.com/open?id={FAKE_FOLDER_ID}"),
            FAKE_FOLDER_ID,
        )


if __name__ == "__main__":
    unittest.main()
