"""Synthetic fixtures only. Do not read real Copilot history during these tests."""

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from session_review.copilot import parse_cli, read_chronicle

NOW = "2026-12-01T09:00:00Z"


def event(kind, data, **fields):
    return json.dumps({"type": kind, "data": data, "timestamp": NOW, **fields})


class CopilotSources(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.log = self.root / "events.jsonl"
        self.db = self.root / "session #1.db"

    def parse(self, *records):
        raw = "\n".join(records).encode("utf-8-sig")
        self.log.write_bytes(raw)
        session = parse_cli(self.log)
        self.assertEqual(raw, self.log.read_bytes())
        return session

    def test_parse_cli_and_match_parallel_completions(self):
        session = self.parse(
            event("session.start", {"sessionId": "root", "context": {"cwd": "/demo"}}),
            event("user.message", {"content": "Check the fix", "agentMode": "autopilot"}),
            event("assistant.message", {"content": "", "toolRequests": [{"toolCallId": "a"}]}),
            event(
                "tool.execution_start",
                {
                    "toolName": "bash",
                    "toolCallId": "a",
                    "arguments": {"command": "npm test", "env": "PRIVATE"},
                },
            ),
            event(
                "tool.execution_start",
                {
                    "toolName": "view",
                    "toolCallId": "b",
                    "arguments": {"file": "PRIVATE"},
                },
                agentId="worker",
            ),
            event(
                "tool.execution_complete",
                {
                    "toolCallId": "b",
                    "success": True,
                    "result": {"content": "PRIVATE"},
                },
                agentId="worker",
            ),
            event(
                "tool.execution_complete",
                {
                    "toolCallId": "a",
                    "success": False,
                    "error": {"message": "PRIVATE"},
                },
            ),
            event("assistant.message_delta", {"deltaContent": "PRIVATE"}),
            event("assistant.message", {"content": "Tests failed.", "reasoningText": "PRIVATE"}),
        )
        self.assertEqual((session.id, session.source, session.project), ("root", "cli", "/demo"))
        self.assertEqual(session.started, NOW)
        self.assertFalse(session.partial)
        self.assertEqual([t.role for t in session.turns], ["user", "tool", "tool", "assistant"])
        self.assertEqual([(t.tool, t.failed) for t in session.turns[1:3]], [("bash", True), ("view", False)])
        self.assertEqual(session.turns[1].text, "npm test")
        self.assertNotIn("PRIVATE", repr(session))

    def test_cli_does_not_count_automatic_messages_or_replays(self):
        user = event("user.message", {"content": "Please continue"}, id="msg1")
        session = self.parse(
            event("session.start", {"detachedFromSpawningParentSessionId": "parent"}),
            event("user.message", {"content": "Injected"}, agentId="worker"),
            event("user.message", {"content": "Injected", "source": "skill-1"}),
            event("user.message", {"content": "Injected", "source": "system"}),
            event("user.message", {"content": "Go on", "isAutopilotContinuation": True}),
            event("user.message", {"content": "Relay", "transformedContent": "<relayed_message>"}),
            event("user.message", {"content": "Prior turn"}, checkpoint=True),
            user,
            user,
        )
        self.assertEqual(session.parent, "parent")
        self.assertEqual([t.text for t in session.turns], ["Please continue"])

    def test_cli_recovers_partial_log(self):
        session = self.parse(
            "[]",
            '{"type":"missing data"}',  # Unknown event types are forward compatible.
            event("user.message", {"content": "Check failure"}),
            event(
                "tool.execution_start",
                {
                    "toolName": "powershell",
                    "toolCallId": "x",
                    "arguments": '{"command":"test"}',
                },
            ),
            event(
                "tool.execution_complete",
                {
                    "toolCallId": "x",
                    "success": True,
                    "result": {"exitCode": 1},
                },
            ),
            event("tool.execution_start", {"toolName": "view", "toolCallId": "y"}),
            '{"type":"incomplete',
        )
        self.assertTrue(session.partial)
        self.assertEqual(session.id, "file:" + str(self.log))
        self.assertEqual(session.malformed, 2)
        self.assertEqual(session.turns[1].text, "test")
        self.assertTrue(session.turns[1].failed)
        self.assertIsNone(session.turns[2].failed)

    def test_cli_empty_session_and_unreadable_input(self):
        self.assertFalse(self.parse(event("session.start", {"sessionId": "empty"})).turns)
        for text in ("", "null", "{}", "unreadable", event("user.message", [])):
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.parse(text)

    def test_export_retains_distinct_fallback_ids(self):
        for name in ("first", "second"):
            self.log = self.root / (name + ".jsonl")
            session = self.parse(event("user.message", {"content": "Check the parser"}))
            self.assertEqual(session.id, "file:" + str(self.log))

    def test_chronicle_preserves_order_and_empty_sessions_without_writes(self):
        db = sqlite3.connect(self.db)
        try:
            db.executescript("""
                CREATE TABLE sessions(id TEXT, cwd TEXT, created_at TEXT);
                CREATE TABLE turns(session_id TEXT, user_message TEXT, assistant_response TEXT,
                                   timestamp TEXT, turn_index INTEGER);
                INSERT INTO sessions VALUES ('a', '/demo', '2026-12-01T12:00:00Z'), ('b', NULL, NULL);
                INSERT INTO turns VALUES ('a', 'Next', NULL, '2026-12-01T12:02:00Z', 2),
                                         ('a', 'First', 'OK', '2026-12-01T12:01:00Z', 1);
            """)
        finally:
            db.close()
        original = self.db.read_bytes()
        a, b = read_chronicle(self.db)
        self.assertEqual(self.db.read_bytes(), original)
        self.assertEqual(list(self.root.iterdir()), [self.db])
        self.assertEqual((a.source, a.id, a.project), ("chronicle", "a", "/demo"))
        self.assertTrue(a.partial)
        self.assertEqual([t.text for t in a.turns], ["First", "OK", "Next"])
        self.assertEqual(a.turns[-1].at, "2026-12-01T12:02:00Z")
        self.assertEqual(b.id, "b")
        self.assertFalse(b.turns)

    def test_chronicle_missing_unsupported_or_hot_store(self):
        with self.assertRaises(OSError):
            read_chronicle(self.db)
        self.assertFalse(self.db.exists())
        db = sqlite3.connect(self.db)
        try:
            db.execute("CREATE TABLE sessions(id TEXT)")
        finally:
            db.close()
        with self.assertRaisesRegex(ValueError, "Chronicle"):
            read_chronicle(self.db)
        wal = self.db.with_name(self.db.name + "-wal")
        wal.write_bytes(b"pending changes")
        with self.assertRaisesRegex(ValueError, "journal"):
            read_chronicle(self.db)
        self.assertEqual(wal.read_bytes(), b"pending changes")
