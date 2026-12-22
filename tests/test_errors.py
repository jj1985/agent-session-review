"""Only independent, confirmed tool failures should become recurring issues."""

import json
import tempfile
import unittest
from pathlib import Path

from session_review.discovery import discover
from session_review.errors import classify
from session_review.report import html, markdown
from session_review.review import review

ERROR = "ModuleNotFoundError: No module named 'private-name'"


class RecurringErrorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def cli(self, name, *, parent="", count=1, prompt=True):
        folder = self.root / name
        folder.mkdir()
        events = [{"type": "session.start", "data": {"sessionId": name, "parentSessionId": parent}}]
        if prompt:
            events.append({"type": "user.message", "data": {"content": "Run the tests"}})
        for n in range(count):
            call = {"toolName": "shell", "toolCallId": str(n)}
            events.extend(
                [
                    {"type": "tool.execution_start", "data": {**call, "arguments": {"command": "pytest"}}},
                    {
                        "type": "tool.execution_complete",
                        "data": {**call, "success": False, "error": {"message": ERROR}},
                    },
                ]
            )
        (folder / "events.jsonl").write_text("\n".join(map(json.dumps, events)), encoding="utf-8")

    def editor(self, name, failed):
        folder = self.root / "chatSessions"
        folder.mkdir(exist_ok=True)
        details = {"output": ERROR}
        if failed is not None:
            details["isError"] = failed
        request = {
            "message": "Check tests",
            "response": [
                {"kind": "toolInvocationSerialized", "toolId": "run_in_terminal", "resultDetails": details},
            ],
        }
        data = {"sessionId": name, "requests": [request]}
        (folder / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")

    def test_diagnostic_categories_are_bounded_and_input_fields_are_ignored(self):
        examples = {
            "Missing dependency": "Cannot find module 'example'",
            "Command unavailable": "shell: runme: command not found",
            "Access denied": "EACCES: permission denied",
            "Missing file or directory": "ENOENT",
            "Rate limit": "HTTP 429",
            "Timeout or connection failure": "ETIMEDOUT",
            "Assertion failure": "AssertionError",
        }
        for category, diagnostic in examples.items():
            with self.subTest(category=category):
                self.assertEqual(classify({"output": [{"value": diagnostic}]}), category)
        self.assertEqual(classify({"input": ERROR, "command": ERROR, "code": 1}), "")
        self.assertEqual(classify("unclassified tool failure"), "")

    def test_cross_source_errors_have_private_event_references(self):
        self.cli("first", count=2)
        self.editor("second", True)
        data, _ = review(discover([self.root]))
        (issue,) = data["recurring_errors"]
        self.assertEqual(issue["category"], "Missing dependency")
        self.assertEqual(issue["affected"], 2)
        self.assertTrue(issue["action"].strip())
        ids = {s["source"]: s["id"] for s in data["sessions"]}
        refs = {item["id"]: item["events"] for item in issue["evidence"]}
        self.assertEqual(refs, {ids["cli"]: [2, 3], ids["vscode"]: [2]})
        for body in (json.dumps(data), html(data), markdown(data)):
            self.assertIn("Missing dependency", body)
            self.assertNotIn("private-name", body)

    def test_retries_in_one_session_do_not_establish_recurrence(self):
        self.cli("first", count=3)
        data, _ = review(discover([self.root]))
        self.assertEqual(data["recurring_errors"], [])

    def test_unconfirmed_success_child_and_promptless_sessions_are_excluded(self):
        self.cli("first")
        self.cli("child", parent="first")
        self.cli("unattended", prompt=False)
        self.editor("successful", False)
        self.editor("unknown", None)
        data, _ = review(discover([self.root]))
        self.assertEqual(data["coverage"]["distinct"], 5)
        self.assertEqual(data["recurring_errors"], [])
