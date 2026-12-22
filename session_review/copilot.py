"""Read GitHub Copilot CLI/App events and the optional local Chronicle index."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

from .errors import classify
from .model import Session, Turn, file_identity


def _text(value: object) -> str:
    return value if isinstance(value, str) else ""


def _automated(data: dict) -> bool:
    # agentMode describes how Copilot worked, not who typed the request.
    sender = _text(data.get("source")).casefold().split("-", 1)[0]
    if sender in {"agent", "skill", "system", "autopilot", "subagent"}:
        return True
    if data.get("isAutopilotContinuation") or data.get("isSynthetic"):
        return True
    # Only check the added envelope. A human may quote a relay in a prompt.
    transformed = _text(data.get("transformedContent")).lstrip()
    return transformed != _text(data.get("content")).lstrip() and transformed.startswith(
        ("<cross_session_message", "<relayed_message", "from_session_id:")
    )


def _command(args: object) -> str:
    # Avoid retaining file contents, environment maps, and arbitrary tool inputs.
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except (ValueError, RecursionError):
            return args
    return _text(args.get("command")) if isinstance(args, dict) else _text(args)


def _failed(data: dict) -> bool | None:
    result = data.get("result")
    exit_code = data.get("exitCode")
    if isinstance(result, dict):
        exit_code = result.get("exitCode", exit_code)
    if data.get("success") is False or data.get("error"):
        return True
    if type(exit_code) is int:
        return exit_code != 0
    return False if data.get("success") is True else None


def parse_cli(path: Path) -> Session:
    """Read one events.jsonl, keeping recoverable records from interrupted writes."""
    session = Session(id=file_identity(path), source="cli")
    pending: dict[str, Turn] = {}
    seen: set[str] = set()
    has_start = False
    with path.open("rb") as stream:
        for line in stream:
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except (ValueError, RecursionError):
                session.malformed += 1
                continue
            if not isinstance(event, dict) or not _text(event.get("type")):
                session.malformed += 1
                continue
            kind = event["type"]
            if event.get("checkpoint") or kind not in (
                "session.start",
                "session.context_changed",
                "user.message",
                "assistant.message",
                "tool.execution_start",
                "tool.execution_complete",
            ):
                continue
            data = event.get("data")
            if not isinstance(data, dict):
                session.malformed += 1
                continue
            event_id = _text(event.get("id"))
            if event_id:
                if event_id in seen:
                    continue
                seen.add(event_id)
            at = _text(event.get("occurredAt")) or _text(event.get("timestamp"))
            session.started = session.started or at
            if kind in ("session.start", "session.context_changed"):
                context = data.get("context")
                cwd = _text(context.get("cwd")) if isinstance(context, dict) else ""
                session.project = session.project or cwd or _text(data.get("cwd"))
                if kind == "session.start":
                    has_start = True
                    session.id = _text(data.get("sessionId")) or session.id
                    session.started = _text(data.get("startTime")) or session.started
                    session.parent = _text(data.get("parentSessionId")) or _text(
                        data.get("detachedFromSpawningParentSessionId")
                    )
            elif kind in ("user.message", "assistant.message"):
                if event.get("agentId") or (kind == "user.message" and _automated(data)):
                    continue
                content = data.get("content")
                if not isinstance(content, str):
                    session.malformed += 1
                elif content or kind == "user.message":
                    session.turns.append(Turn(kind.split(".")[0], content, at))
            else:
                call_id = _text(data.get("toolCallId"))
                tool = _text(data.get("toolName")) or _text(data.get("mcpToolName"))
                if kind == "tool.execution_start":
                    call = Turn("tool", _command(data.get("arguments")), at, tool or "unknown")
                    session.turns.append(call)
                    if not call_id or not tool or call_id in pending:
                        session.malformed += 1
                    if call_id:
                        pending[call_id] = call
                else:
                    call = pending.pop(call_id, None)
                    if call is None:
                        # A clipped log can start with a completion. Preserve its status.
                        call = Turn("tool", at=at, tool=tool or "unknown")
                        session.turns.append(call)
                        session.malformed += 1
                    call.failed = _failed(data)
                    if call.failed:
                        call.error_category = classify(
                            data.get("error"), data.get("result"), data.get("stderr")
                        )
    if not has_start and not session.turns:
        raise ValueError("No recognizable Copilot CLI session records")
    session.partial = bool(session.malformed or pending or not has_start)
    return session


def _read_index(db: sqlite3.Connection) -> list[Session]:
    db.execute("PRAGMA trusted_schema = OFF")
    db.execute("PRAGMA temp_store = MEMORY")
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    if not {"sessions", "turns"} <= tables:
        raise ValueError("Expected Chronicle sessions and turns tables")
    sessions = {r[1] for r in db.execute("PRAGMA table_info(sessions)")}
    turns = {r[1] for r in db.execute("PRAGMA table_info(turns)")}
    if "id" not in sessions or not {"session_id", "user_message", "turn_index"} <= turns:
        raise ValueError("Unsupported Chronicle session or turn columns")

    # Optional projection uses constant names, never identifiers from the input.
    cwd = "s.cwd" if "cwd" in sessions else "NULL"
    created = "s.created_at" if "created_at" in sessions else "NULL"
    timestamp = "t.timestamp" if "timestamp" in turns else "NULL"
    response = "t.assistant_response" if "assistant_response" in turns else "NULL"
    rows = db.execute(f"""
        SELECT s.id, {cwd}, {created}, {timestamp}, t.user_message, {response}
        FROM sessions AS s LEFT JOIN turns AS t ON t.session_id = s.id
        ORDER BY s.id, t.turn_index
    """)
    result: list[Session] = []
    for sid, project, started, at, prompt, answer in rows:
        if not _text(sid):
            raise ValueError("Invalid Chronicle session ID")
        if not result or result[-1].id != sid:
            result.append(Session(sid, "chronicle", _text(project), _text(started), partial=True))
        session = result[-1]
        session.started = session.started or _text(at)
        if _text(prompt):
            session.turns.append(Turn("user", prompt, _text(at)))
        if _text(answer):
            session.turns.append(Turn("assistant", answer, _text(at)))
    return result


def read_chronicle(path: Path) -> list[Session]:
    """Read a closed session-store.db. Chronicle can truncate text and lacks tool events."""
    path = path.resolve(strict=True)
    # immutable prevents SQLite from creating or touching -shm, but ignores WAL data.
    # Refuse a hot store instead of reporting an incomplete snapshot as current.
    for suffix in ("-wal", "-journal"):
        sidecar = path.with_name(path.name + suffix)
        if sidecar.exists() and sidecar.stat().st_size:
            raise ValueError("Active Chronicle journal. Close Copilot or use event files.")
    try:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
            return _read_index(db)
    except sqlite3.Error as exc:
        raise ValueError("Unreadable Chronicle database") from exc
