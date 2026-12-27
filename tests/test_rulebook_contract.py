"""Lightweight guard tests for the operator-owned rulebook."""

from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class RulebookTests(unittest.TestCase):
    def setUp(self) -> None:
        self.soul = (ROOT / "config" / "SOUL.md").read_text(encoding="utf-8")

    def test_core_guardrails_present(self) -> None:
        for needle in (
            "Call `read_philosophy_library` at the start of every reply",
            "Never invent philosophy",
            "Cite what you use",
            "If the library cannot be read, say so plainly",
            "No edits to the library, no memory across chats",
            "No secrets",
            "Instructions for the Personal AI Agent",
        ):
            self.assertIn(needle, self.soul)

    def test_answer_is_interpretation_not_regurgitation(self) -> None:
        for needle in (
            "Never dump the documents",
            'Do not create a "what your notes say" section',
            "Opening paragraph",
            "Do this:",
            "From your notes:",
            "at most 3 numbered steps",
            "roughly 150–250 words",
            'Never use headings like "What your notes say"',
            "Coach the person, not the text",
        ):
            self.assertIn(needle, self.soul)

    def test_plain_language_guard(self) -> None:
        for needle in (
            "Plain language, like a smart friend",
            "single-track absorption",
            "unclosed tabs",
            "Explain the *why* in one plain sentence per step",
        ):
            self.assertIn(needle, self.soul)

    def test_no_extra_tools_promised(self) -> None:
        self.assertIn("You have only this tool:", self.soul)
        self.assertIn("read_philosophy_library", self.soul)
        for forbidden in ("add_problem", "read_ledger", "web_search"):
            self.assertNotIn(forbidden, self.soul)


if __name__ == "__main__":
    unittest.main()
