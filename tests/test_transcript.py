"""Exercise explicit transcript access using only synthetic sessions."""

import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing, redirect_stderr, redirect_stdout
from pathlib import Path

from session_review.__main__ import main
from session_review.signals import alias

CLI = alias("s", "example-cli")
EDITOR = alias("s", "example-editor")
QUESTION = "Check example α.\n\x1b[31mSecond line."


class TranscriptTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "private sources"
        chats = self.root / "chatSessions"
        chats.mkdir(parents=True)
        for sid, text in [("example-editor", "Review my changes"), ("unselected", "OTHER_SESSION")]:
            chat = {"sessionId": sid, "requests": [{"message": text, "response": ["Looks good"]}]}
            (chats / f"{sid}.json").write_text(json.dumps(chat), encoding="utf-8")

        events = [
            ("session.start", {"sessionId": "example-cli"}),
            ("user.message", {"content": QUESTION}),
            (
                "tool.execution_start",
                {"toolCallId": "1", "toolName": "shell", "arguments": {"command": "pytest PRIVATE_COMMAND"}},
            ),
            (
                "tool.execution_complete",
                {"toolCallId": "1", "success": True, "result": {"content": "PRIVATE_OUTPUT"}},
            ),
            ("assistant.message", {"content": "Checked example", "reasoningText": "PRIVATE_REASONING"}),
            ("user.message", {"content": "Repeat please"}),
            ("assistant.message", {"content": "Completed again"}),
        ]
        records = [json.dumps({"type": kind, "data": data}) for kind, data in events]
        (self.root / "events.jsonl").write_text("\n".join(records), encoding="utf-8")

    def invoke(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                status = main([*args, "--input", str(self.root)])
            except SystemExit as exc:
                status = exc.code
        self.assertNotIn("PRIVATE_", out.getvalue() + err.getvalue())
        self.assertNotIn("OTHER_SESSION", out.getvalue() + err.getvalue())
        return status, out.getvalue()

    def test_only_requested_sessions_and_safe_json_lines(self):
        status, output = self.invoke("transcript", CLI, EDITOR)
        self.assertEqual(status, 0)
        self.assertNotIn("\x1b", output)
        self.assertNotIn("example-cli", output)
        rows = [json.loads(line) for line in output.splitlines()]
        self.assertCountEqual([r["id"] for r in rows if r["role"] == "end"], [CLI, EDITOR])
        self.assertEqual({r["id"] for r in rows}, {CLI, EDITOR})
        messages = [r for r in rows if r["role"] != "end"]
        self.assertTrue(all(r["partial"] is False for r in messages))
        self.assertEqual(
            [r["text"] for r in messages if r["id"] == EDITOR], ["Review my changes", "Looks good"]
        )
        self.assertEqual(
            [r["text"] for r in messages if r["id"] == CLI and r["role"] == "user"],
            [QUESTION, "Repeat please"],
        )

    def test_range_is_inclusive_and_counts_tool_events(self):
        status, output = self.invoke("transcript", CLI, "--from-event", "2", "--to-event", "4")
        self.assertEqual(status, 0)
        rows = [json.loads(line) for line in output.splitlines()]
        self.assertEqual([r["role"] for r in rows], ["tool", "assistant", "user", "end"])
        self.assertEqual([r["event"] for r in rows[:-1]], [2, 3, 4])
        self.assertNotIn("text", rows[0])
        self.assertEqual((rows[0]["stage"], rows[0]["status"]), ("check", "passed"))
        self.assertEqual(rows[1]["text"], "Checked example")
        self.assertNotIn("Second line", output)
        self.assertNotIn("Completed again", output)

    def test_missing_reference_and_invalid_range(self):
        self.assertEqual(self.invoke("transcript", CLI, alias("f", "file-handle")), (1, ""))
        self.assertEqual(self.invoke("transcript", alias("s", "missing")), (1, ""))
        self.assertEqual(self.invoke("transcript", CLI, "--from-event", "4", "--to-event", "2"), (2, ""))
        self.assertEqual(self.invoke("transcript", CLI, "--from-event", "0"), (2, ""))

    def test_empty_range_reports_zero_events(self):
        status, output = self.invoke("transcript", CLI, "--from-event", "99")
        self.assertEqual(status, 0)
        end = json.loads(output)
        self.assertEqual((end["role"], end["emitted"], end["total_events"]), ("end", 0, 5))

    def test_damaged_log_stays_partial_and_duplicate_ids_emit_once(self):
        with (self.root / "events.jsonl").open("a", encoding="utf-8") as log:
            log.write("\n{unfinished")
        status, output = self.invoke("transcript", CLI, CLI, "--to-event", "1")
        self.assertEqual(status, 0)
        user, end = map(json.loads, output.splitlines())
        self.assertTrue(user["partial"] and end["partial"])
        self.assertEqual((user["text"], end["emitted"], end["total_events"]), (QUESTION, 1, 5))

    def test_chronicle_opt_in_selects_only_one_session_in_shared_database(self):
        with closing(sqlite3.connect(self.root / "session-store.db")) as db:
            db.executescript("""
                CREATE TABLE sessions(id TEXT);
                CREATE TABLE turns(session_id TEXT, turn_index INTEGER, user_message TEXT, assistant_response TEXT);
                INSERT INTO sessions VALUES ('selected'), ('other');
                INSERT INTO turns VALUES ('selected', 1, 'Which test?', 'Unit test'),
                                         ('other', 1, 'OTHER_SESSION', 'PRIVATE_REPLY');
            """)
        sid = alias("s", "selected")
        self.assertEqual(self.invoke("transcript", sid), (1, ""))
        status, output = self.invoke("transcript", sid, "--chronicle")
        self.assertEqual(status, 0)
        rows = list(map(json.loads, output.splitlines()))
        self.assertTrue(all(r["id"] == sid and r["partial"] and r["source"] == "chronicle" for r in rows))
        self.assertEqual([r["role"] for r in rows], ["user", "assistant", "end"])
        self.assertEqual([r["text"] for r in rows[:-1]], ["Which test?", "Unit test"])

    def test_scan_and_trace_remain_content_free(self):
        dest = self.root.parent / "report"
        status, scan = self.invoke("scan", "--output", str(dest))
        self.assertEqual(status, 0)
        status, trace = self.invoke("trace", CLI)
        self.assertEqual(status, 0)
        combined = scan + trace + "".join(p.read_text(encoding="utf-8") for p in dest.iterdir())
        for content in ("PRIVATE_", "OTHER_SESSION", "Second line", "Checked example", "Review my changes"):
            self.assertNotIn(content, combined)
