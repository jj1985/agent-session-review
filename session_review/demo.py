"""Small artificial histories for the demo. They use the production readers."""

import json
from pathlib import Path


def _log(root: Path, sid: str, number: int, prompt: str, correction: str, outcomes: list[bool]) -> None:
    events = []

    def event(kind, **data):
        events.append(
            {
                "type": kind,
                "data": data,
                "id": f"msg-{len(events)}",
                "timestamp": f"2026-10-{number:02d}T12:{len(events):02d}:00Z",
            }
        )

    event("session.start", sessionId=sid, context={"cwd": "/synthetic/store"})
    event("user.message", content=prompt)
    for tool in ("view", "edit"):
        event("tool.execution_start", toolCallId=tool, toolName=tool, arguments={})
        event("tool.execution_complete", toolCallId=tool, success=True)
    for n, success in enumerate(outcomes):
        event(
            "tool.execution_start",
            toolCallId=str(n),
            toolName="shell",
            arguments={"command": "python -m pytest cart"},
        )
        error = {} if success else {"message": "ModuleNotFoundError: No module named 'demo_cart'"}
        event("tool.execution_complete", toolCallId=str(n), success=success, error=error)
        if n == 0 and correction:
            event("assistant.message", content="Done.")
            event("user.message", content=correction)
    event("assistant.message", content="Checks passed." if outcomes[-1] else "This remains unresolved.")
    path = root / "session-state" / sid
    path.mkdir(parents=True)
    (path / "events.jsonl").write_text("\n".join(map(json.dumps, events)), encoding="utf-8")


def populate(root: Path) -> None:
    _log(root, "a", 1, "Fix the cart", "No, only change the validator.", [False, False, True])
    _log(root, "b", 8, "Fix the cart", "Still broken. Do not change the schema.", [False, False])
    _log(root, "c", 15, "Fix the cart validator and run the cart tests.", "", [True])
    _log(root, "d", 20, "Review the cart validation change.", "", [True])
    folder = root / "workspaceStorage" / "synthetic" / "chatSessions"
    folder.mkdir(parents=True)
    snapshot = {"sessionId": "e", "creationDate": 1792233600000, "requests": []}
    append = {
        "kind": 2,
        "k": ["requests"],
        "v": [
            {"message": {"text": "Improve this."}, "response": [{"value": "What would you like to change?"}]}
        ],
    }
    (folder / "e.jsonl").write_text(
        json.dumps({"kind": 0, "v": snapshot}) + "\n" + json.dumps(append), encoding="utf-8"
    )
    (folder / "f.json").write_text(
        json.dumps(
            {
                "sessionId": "f",
                "creationDate": 1792233600000,
                "requests": [{"message": {"text": "Review my test coverage."}, "response": []}],
            }
        ),
        encoding="utf-8",
    )
