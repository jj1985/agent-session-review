"""Checks for noisy exports, misleading tool names and invalid baselines."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from session_review.discovery import default_roots, discover, read_file
from session_review.model import Session, Turn
from session_review.review import previous_rates
from session_review.signals import analyze


class EdgeCaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_standalone_extension_transcripts_in_server_profile(self):
        folder = self.root / ".vscode-server/data/User/GitHub.copilot-chat/transcripts"
        folder.mkdir(parents=True)
        path = folder / "chat.jsonl"
        path.write_text('{"type":"user.message","data":{"content":"Run checks"}}', encoding="utf-8")
        with patch.object(Path, "home", return_value=self.root), patch.dict("os.environ", {}, clear=True):
            self.assertIn(folder, default_roots(False))
            self.assertEqual(discover([]).files, [("cli", path)])

    def test_direct_jsonl_detection_recovers_after_corrupt_lines(self):
        for source, record in [
            ("cli", {"type": "session.start", "data": {"sessionId": "a"}}),
            ("vscode", {"kind": 0, "v": {"sessionId": "a", "requests": []}}),
        ]:
            with self.subTest(source=source):
                path = self.root / "export.jsonl"
                path.write_bytes(b"\xff\n[broken\n" + json.dumps(record).encode())
                (item,) = discover([path]).files
                (session,) = read_file(*item)
                self.assertEqual((session.source, session.malformed), (source, 2))
                self.assertTrue(session.partial)

    def test_evidence_requires_an_actual_check_invocation(self):
        def signals(command, tool="shell", failed=False):
            session = Session(
                "s",
                "cli",
                turns=[
                    Turn("tool", command, tool=tool, failed=failed),
                    Turn("assistant", "Done."),
                ],
            )
            return analyze(session)["signals"]

        for command in [
            "echo tests",
            "cat tests/test.py",
            "git checkout -b test",
            "echo 'npm test'",
            "git diff --check",
            "pytest --version",
            "pytest || true",
            "pytest; echo ok",
        ]:
            with self.subTest(command=command):
                self.assertNotIn("check", signals(command))
                self.assertNotIn("claim", signals(command, failed=True))
        for command in [
            "npm test",
            "pnpm run test:ci",
            "uv run pytest -q",
            "python -B -m unittest discover",
            "cargo test",
            "dotnet build",
            r".\.venv\Scripts\python.exe -m pytest",
            "ruff check .",
        ]:
            with self.subTest(command=command):
                self.assertIn("check", signals(command))
                self.assertIn("claim", signals(command, failed=True))
        self.assertIn("check", signals("", tool="run_tests"))
        self.assertNotIn("check", signals("", tool="run_tests", failed=None))

    def test_non_object_rates_rejected_cleanly(self):
        for rates in (None, "invalid", 5):
            with self.subTest(rates=rates):
                path = self.root / "summary.json"
                path.write_text(json.dumps({"schema": 1, "rates": rates}), encoding="utf-8")
                with self.assertRaises(ValueError):
                    previous_rates(path, {"Redirect wording": [0, 1]})
