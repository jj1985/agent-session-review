"""Exercise only artificial stores under a temporary directory."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from session_review.__main__ import main
from session_review.demo import populate


class CommandTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.source = self.base / "private sources"
        self.dest = self.base / "out"
        self.inputs = ["--input", self.source]

    def invoke(self, *args):
        stream = io.StringIO()
        with redirect_stdout(stream), redirect_stderr(stream):
            status = main([str(s) for s in args])
        return status, stream.getvalue()

    def test_blank_input_is_rejected(self):
        with self.assertRaises(SystemExit) as exc:
            self.invoke("scan", "--input", "   ")
        self.assertEqual(exc.exception.code, 2)

    def test_same_named_exports_without_ids_survive(self):
        paths = []
        for name in ("alpha", "beta"):
            folder = self.base / name
            folder.mkdir()
            export = folder / "chat.json"
            export.write_text(json.dumps({"requests": [{"message": {"text": name}}]}), encoding="utf-8")
            paths.extend(["--input", export])
        self.assertEqual(self.invoke("scan", *paths, "--output", self.dest)[0], 0)
        data = json.loads((self.dest / "summary.json").read_text(encoding="utf-8"))
        self.assertEqual(data["coverage"]["included"], 2)
        self.assertEqual(data["coverage"]["duplicates"], 0)

    def test_demo_and_metadata_only_doctor(self):
        with patch("session_review.discovery.default_roots", side_effect=AssertionError):
            rc, _ = self.invoke("demo", "--output", self.dest)
        self.assertEqual(rc, 0)
        d = json.loads((self.dest / "summary.json").read_text(encoding="utf-8"))
        self.assertTrue(d["demo"])
        self.assertEqual(d["coverage"]["included"], 6)
        self.assertGreaterEqual(len(d["candidates"]), 2)
        self.assertEqual(
            {f["code"] for f in d["findings"]},
            {"check", "redirect", "scope", "claim", "brief", "recover", "retry"},
        )
        populate(self.source)
        with patch.object(Path, "open", side_effect=AssertionError):
            rc, counts = self.invoke("doctor", *self.inputs)
        self.assertEqual(rc, 0)
        self.assertIn("6 candidate", counts)

    def test_compare_locate_and_trace(self):
        populate(self.source)
        rc, _ = self.invoke("scan", *self.inputs, "--until", "2026-10-08", "--output", self.dest)
        self.assertEqual(rc, 0)
        baseline = self.dest / "summary.json"
        data = json.loads(baseline.read_text(encoding="utf-8"))
        self.assertEqual(data["coverage"]["included"], 2)
        self.assertEqual(data["rates"]["Repeated failures"], [2, 2])
        sid = data["sessions"][0]["id"]
        rc, trace = self.invoke("trace", sid, *self.inputs)
        self.assertEqual(rc, 0)
        self.assertIn("check (failed)", trace)
        self.assertNotIn("Fix the cart", trace)
        self.assertNotIn("pytest", trace)
        rc, output = self.invoke("locate", sid, *self.inputs)
        self.assertEqual(rc, 0)
        self.assertIn("events.jsonl", output)
        self.assertEqual(self.invoke("locate", "s-invalid", *self.inputs)[0], 1)
        dest = self.base / "later"
        rc, _ = self.invoke(
            "scan", *self.inputs, "--output", dest, "--since", "2026-10-09", "--previous", baseline
        )
        self.assertEqual(rc, 0)
        new = json.loads((dest / "summary.json").read_text(encoding="utf-8"))
        self.assertEqual(new["previous"], data["rates"])
        self.assertEqual(new["coverage"]["included"], 4)

    def test_empty_invalid_and_partial_inputs(self):
        rc, _ = self.invoke("scan", *self.inputs, "--output", self.dest)
        self.assertEqual(rc, 1)
        self.assertTrue((self.dest / "report.html").exists())
        self.assertEqual(self.invoke("scan", *self.inputs, "--output", self.dest)[0], 2)
        populate(self.source)
        rc, _ = self.invoke("scan", *self.inputs, "--since", "2026-11-01", "--until", "2026-10-01")
        self.assertEqual(rc, 2)
        rc, _ = self.invoke(
            "scan",
            *self.inputs,
            "--strict",
            "--input",
            self.base / "missing",
            "--output",
            self.base / "partial",
        )
        self.assertEqual(rc, 1)

    def test_different_requests_are_not_a_template(self):
        populate(self.source)
        b = self.source / "session-state" / "b" / "events.jsonl"
        replacement = b.read_text(encoding="utf-8").replace("Fix the cart", "Do not fix the cart")
        b.write_text(replacement, encoding="utf-8")
        self.invoke("scan", *self.inputs, "--output", self.dest)
        data = json.loads((self.dest / "summary.json").read_text(encoding="utf-8"))
        self.assertFalse(any(item["pattern"] == "Same opening request" for item in data["candidates"]))
        self.assertNotIn("fix the cart", json.dumps(data).lower())
