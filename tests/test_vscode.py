"""Synthetic VS Code files only. Never discover or read the developer's sessions."""

import json
import tempfile
import unittest
from pathlib import Path

from session_review.vscode import parse_vscode


class VSCodeReaderTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "workspaceStorage" / "project-hash" / "chatSessions"
        self.root.mkdir(parents=True)

    def snapshot(self, requests, **fields):
        path = self.root / "local.json"
        path.write_text(json.dumps(dict(requests=requests, **fields)), encoding="utf-8-sig")
        return parse_vscode(path)

    def replay(self, *lines):
        path = self.root / "local.jsonl"
        body = "\n".join(line if isinstance(line, str) else json.dumps(line) for line in lines)
        path.write_bytes(body.encode("utf-8"))
        return parse_vscode(path)

    def test_snapshot_strings_markdown_timestamps_and_fallback_id(self):
        session = self.snapshot(
            [
                {"timestamp": 1735689600000, "message": "Open the sample", "response": "Ready."},
                {
                    "message": {"text": "Check résumé"},
                    "response": [
                        {"kind": "thinking", "value": "internal"},
                        {"kind": "markdownContent", "content": {"value": "Checked."}},
                        {"value": "Looks good."},
                    ],
                    "responseTimestamp": "2025-01-01T02:01:00+02:00",
                },
            ]
        )
        self.assertEqual(
            (session.id, session.project, session.source),
            ("file:" + str(self.root / "local.json"), "project-hash", "vscode"),
        )
        self.assertEqual(session.started, "2025-01-01T00:00:00Z")
        self.assertEqual(session.turns[-1].at, "2025-01-01T00:01:00Z")
        self.assertEqual(
            [t.text for t in session.turns],
            [
                "Open the sample",
                "Ready.",
                "Check résumé",
                "Checked.\nLooks good.",
            ],
        )
        self.assertFalse(session.partial)

    def test_replay_nested_set_push_truncate_delete_and_replace_tail(self):
        session = self.replay(
            {"kind": 0, "v": {"sessionId": "saved", "requests": []}},
            {
                "kind": 2,
                "k": ["requests"],
                "v": [
                    {"message": {"text": "Draft"}, "isSystemInitiated": True},
                    {"message": "Removed"},
                ],
            },
            {"kind": 1, "k": ["requests", 0, "message", "text"], "v": "Final question"},
            {"kind": 3, "k": ["requests", 0, "isSystemInitiated"]},
            {"kind": 2, "k": ["requests", 0, "response"], "v": [{"value": "First"}, {"value": "Old"}]},
            {"kind": 2, "k": ["requests", 0, "response"], "i": 1, "v": [{"value": "Updated"}]},
            {"kind": 2, "k": ["requests"], "i": 1},
        )
        self.assertEqual(session.id, "saved")
        self.assertEqual([t.text for t in session.turns], ["Final question", "First\nUpdated"])
        self.assertEqual(session.malformed, 0)

    def test_terminal_status_and_duplicate_metadata(self):
        action = {
            "kind": "toolInvocationSerialized",
            "toolCallId": "one",
            "toolId": "run_in_terminal",
            "isConfirmed": {"type": 1},
            "isComplete": True,
            "toolSpecificData": {
                "kind": "terminal",
                "commandLine": {"original": "pytest", "userEdited": "pytest -x"},
                "terminalCommandState": {"exitCode": 1},
            },
            "resultDetails": {"isError": False, "output": ["private output"]},
        }
        session = self.snapshot(
            [
                {
                    "message": "Run tests",
                    "response": [
                        action,
                        action,
                        dict(action, toolCallId="denied", isConfirmed={"type": 0}),
                        dict(action, toolCallId="skipped", isConfirmed={"type": 5}),
                        {"kind": "toolInvocation", "toolId": "read_file", "resultError": "missing file"},
                        {
                            "kind": "toolInvocation",
                            "toolId": "edit_file",
                            "resultDetails": {"isError": False},
                        },
                        {"kind": "toolInvocation", "toolId": "apply_patch", "isComplete": True},
                    ],
                    "result": {
                        "metadata": {"toolCallRounds": [{"toolCalls": [{"id": "one", "name": "terminal"}]}]}
                    },
                }
            ]
        )
        tools = [t for t in session.turns if t.role == "tool"]
        self.assertEqual(
            [(t.tool, t.text, t.failed) for t in tools],
            [
                ("run_in_terminal", "pytest -x", True),
                ("read_file", "", True),
                ("edit_file", "", False),
                ("apply_patch", "", None),
            ],
        )

    def test_metadata_only_does_not_imply_success(self):
        calls = [{"name": "terminal", "arguments": json.dumps({"command": "npm test"})}]
        session = self.snapshot(
            [
                {
                    "message": "Try it",
                    "result": {"metadata": {"toolCallRounds": [{"toolCalls": json.dumps(calls)}]}},
                }
            ]
        )
        self.assertEqual(session.turns[1].text, "npm test")
        self.assertIsNone(session.turns[1].failed)

    def test_preserve_order_around_terminal_results(self):
        session = self.snapshot(
            [
                {
                    "message": "Check test suite",
                    "response": [
                        {"value": "Done with edits."},
                        {
                            "kind": "toolInvocationSerialized",
                            "toolId": "terminal",
                            "toolSpecificData": {
                                "command": "pytest",
                                "terminalCommandState": {"exitCode": 1},
                            },
                        },
                        {"value": "The test failed."},
                        {
                            "kind": "toolInvocationSerialized",
                            "toolId": "terminal",
                            "toolSpecificData": {
                                "command": "pytest",
                                "terminalCommandState": {"exitCode": 0},
                            },
                        },
                        {"value": "Confirmed."},
                    ],
                }
            ]
        )
        self.assertEqual(
            [t.role for t in session.turns], ["user", "assistant", "tool", "assistant", "tool", "assistant"]
        )
        self.assertEqual([t.failed for t in session.turns if t.role == "tool"], [True, False])

    def test_system_and_delegated_requests_are_not_human_prompts(self):
        session = self.snapshot(
            [
                {"message": "Hidden input", "requestHiddenFromTranscript": True},
                {"message": "Scheduled", "isSystemInitiated": True},
                {"message": "Merge", "requestSource": "agentMerge"},
                {
                    "message": "Delegated",
                    "origin": {
                        "kind": "delegation",
                        "sourceSessionResource": {"scheme": "vscode-chat-session", "path": "/cGFyZW50"},
                    },
                },
                {"message": "Human follow-up"},
            ]
        )
        self.assertEqual(session.parent, "parent")
        self.assertEqual([t.text for t in session.turns if t.role == "user"], ["Human follow-up"])
        self.assertEqual(session.malformed, 0)

    def test_malformed_lines_mark_partial_without_changing_previous_messages(self):
        session = self.replay(
            {"kind": 0, "v": {"requests": [{"message": "Keep this"}]}},
            {"kind": 1, "k": ["requests", -1, "message"], "v": "Invalid overwrite"},
            {"kind": 2, "k": ["requests"], "i": 1000000000},
            {"kind": 123, "k": ["requests"], "v": []},
            '{"kind":1,',
        )
        self.assertEqual(session.turns[0].text, "Keep this")
        self.assertTrue(session.partial)
        self.assertEqual(session.malformed, 4)

    def test_no_usable_snapshot(self):
        for entry in ("", "{", {"kind": 1, "k": ["requests"], "v": []}, {"kind": 0, "v": {}}):
            with self.subTest(entry=entry), self.assertRaises(ValueError):
                self.replay(entry)
        with self.assertRaises(ValueError):
            self.snapshot("wrong type")
