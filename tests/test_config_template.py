"""Guard tests for the operator-owned Hermes config template."""

from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ConfigTemplateTests(unittest.TestCase):
    def test_destructive_slash_confirmations_are_disabled(self) -> None:
        template = (ROOT / "config" / "config.yaml.template").read_text(encoding="utf-8")
        self.assertIn("approvals:\n  destructive_slash_confirm: false", template)


if __name__ == "__main__":
    unittest.main()
