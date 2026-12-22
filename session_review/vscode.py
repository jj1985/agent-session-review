"""Read VS Code Chat snapshots and replay its append-only object mutation log.

Format references in microsoft/vscode under src/vs/workbench/contrib/chat/common:
model/{objectMutationLog,chatSessionOperationLog,chatUri}.ts and chatService/chatService.ts.
Replay each log into one current conversation.
"""

import base64
import json
from datetime import UTC, datetime
from pathlib import Path

from .errors import classify
from .model import Session, Turn, file_identity


def _obj(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def _text(value: object) -> str:
    return value if isinstance(value, str) else ""


def _utc(value: object) -> str:
    try:
        if type(value) in (int, float):
            # VS Code Date.now() is expressed in milliseconds.
            dt = datetime.fromtimestamp(value / 1000, tz=UTC)
        else:
            dt = datetime.fromisoformat(_text(value))
            if not dt.tzinfo:
                return ""
        return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")
    except (OverflowError, ValueError, OSError):
        return ""


def _apply(state: dict | None, op: dict) -> dict:
    """Apply one decoded operation. Reject malformed paths before mutating state."""
    kind = op["kind"]
    if type(kind) is not int:
        raise ValueError
    if kind == 0 and isinstance(op.get("v"), dict):
        return op["v"]
    keys = op.get("k")
    if state is None or not isinstance(keys, list) or not keys:
        raise ValueError
    node = state
    for index, key in enumerate(keys):
        if isinstance(node, list):
            if type(key) is not int or not 0 <= key < len(node):
                raise ValueError
        elif not isinstance(node, dict) or not isinstance(key, str):
            raise TypeError
        if index < len(keys) - 1:
            node = node[key]

    if kind == 1:
        node[key] = op["v"]
    elif kind == 2:
        items = node.get(key) if isinstance(node, dict) else node[key]
        if items is None:
            items = []
        values = op.get("v", [])
        if not isinstance(items, list) or not isinstance(values, list):
            raise ValueError
        start = op.get("i", len(items))
        if type(start) is not int or not 0 <= start <= len(items):
            raise ValueError
        items[start:] = values  # An index replaces the tail, including a truncate-only edit.
        node[key] = items
    elif kind == 3:
        if isinstance(node, dict):
            node.pop(key, None)
        else:
            node[key] = None  # Preserve indices for subsequent operations.
    else:
        raise ValueError
    return state


def _snapshot(path: Path) -> tuple[object, int]:
    with path.open("rb") as stream:
        if path.suffix.lower() == ".json":
            try:
                return json.load(stream), 0
            except (ValueError, RecursionError):
                raise ValueError("Invalid VS Code snapshot") from None
        state, malformed = None, 0
        for line in stream:
            if not line.strip():
                continue
            try:
                state = _apply(state, _obj(json.loads(line)))
            except (ValueError, KeyError, TypeError, RecursionError):
                malformed += 1
    return state, malformed


def _parent(origin: dict) -> str:
    resource = _obj(origin.get("sourceSessionResource"))
    if resource.get("scheme") == "vscode-chat-session":
        encoded = _text(resource.get("path")).lstrip("/")
        try:
            return base64.b64decode(encoded + "==", altchars=b"-_").decode("utf-8")
        except ValueError:
            pass
    return ""


def _command(value: object) -> str:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (ValueError, RecursionError):
            return ""
    return _text(_obj(value).get("command"))


def _tool(part: dict, at: str) -> Turn | None:
    confirmed = part.get("isConfirmed")
    if confirmed is False or _obj(confirmed).get("type") in (0, 5, "denied", "skipped"):
        return None
    data = _obj(part.get("toolSpecificData"))
    details = _obj(part.get("resultDetails"))
    terminal = _obj(data.get("terminalCommandState"))
    cmd = _obj(data.get("commandLine"))
    command = (
        _text(cmd.get("userEdited"))
        or _text(cmd.get("toolEdited"))
        or _text(cmd.get("original"))
        or _text(data.get("commandLine"))
        or _text(data.get("command"))
        or _command(part.get("arguments"))
        or _command(details.get("input"))
    )
    name = _text(part.get("toolId")) or _text(part.get("name")) or _text(data.get("kind"))
    exit_code = terminal.get("exitCode", details.get("exitCode", part.get("exitCode")))
    error = part.get("resultError")
    failed = None
    if error or details.get("isError") is True or part.get("isError") is True:
        failed = True
    elif type(exit_code) is int:
        failed = exit_code != 0
    elif error is False or details.get("isError") is False or part.get("isError") is False:
        failed = False
    category = classify(error, details, data.get("terminalCommandOutput")) if failed else ""
    return Turn("tool", command, _utc(part.get("startedAt")) or at, name or "unknown", failed, category)


def _metadata_tools(request: dict, session: Session, at: str) -> None:
    """Fall back to tool calls in older exports. A call alone has unknown status."""
    metadata = _obj(_obj(request.get("result")).get("metadata"))
    rounds = metadata.get("toolCallRounds")
    if not isinstance(rounds, list):
        return
    seen = set()
    for entry in rounds:
        calls = _obj(entry).get("toolCalls", [])
        if isinstance(calls, str):
            try:
                calls = json.loads(calls)
            except (ValueError, RecursionError):
                calls = None
        if not isinstance(calls, list):
            session.malformed += 1
            continue
        for call in calls:
            if not isinstance(call, dict):
                session.malformed += 1
                continue
            ident = _text(call.get("id"))
            if ident and ident in seen:
                continue
            seen.add(ident)
            turn = _tool(call, at)
            if turn:
                session.turns.append(turn)


def _response(request: dict, session: Session, at: str) -> None:
    parts = request.get("response")
    if parts is None:
        parts = []
    elif isinstance(parts, str):
        parts = [parts]
    elif not isinstance(parts, list):
        session.malformed += 1
        return
    prose, seen = [], set()

    def flush_prose() -> None:
        # Preserve order around checks. "Done" before a failed tool call is not
        # evidence that the agent claimed success after seeing the failure.
        answer = "\n".join(s for s in prose if s.strip())
        if answer:
            session.turns.append(Turn("assistant", answer, _utc(request.get("responseTimestamp")) or at))
        prose.clear()

    for part in parts:
        if isinstance(part, str):
            prose.append(part)
            continue
        if not isinstance(part, dict):
            session.malformed += 1
            continue
        kind = part.get("kind")
        if kind in ("toolInvocationSerialized", "toolInvocation"):
            ident = _text(part.get("toolCallId"))
            if ident and ident in seen:
                continue
            seen.add(ident)
            turn = _tool(part, at)
            if turn:
                flush_prose()
                session.turns.append(turn)
        elif kind in (None, "markdownContent"):
            content = part.get("content", part)
            prose.append(_text(content) or _text(_obj(content).get("value")))

    if not seen:
        _metadata_tools(request, session, at)
    flush_prose()


def parse_vscode(path: Path) -> Session:
    """Read a single local chat file. Never follow paths or load referenced attachments."""
    state, malformed = _snapshot(path)
    requests = _obj(state).get("requests")
    if not isinstance(requests, list) or (requests and not any(isinstance(r, dict) for r in requests)):
        raise ValueError("Missing VS Code chat requests or initial snapshot")
    session = Session(
        id=_text(state.get("sessionId")) or file_identity(path),
        source="vscode",
        project=path.parent.parent.name,
        started=_utc(state.get("creationDate")),
        malformed=malformed,
        parent=_text(state.get("parentSessionId")),
    )
    for request in requests:
        if not isinstance(request, dict):
            session.malformed += 1
            continue
        at = _utc(request.get("timestamp"))
        session.started = session.started or at
        origin = _obj(request.get("origin"))
        delegated = origin.get("kind") == "delegation"
        if delegated and not session.turns:
            session.parent = session.parent or _parent(origin)
        hidden = any(
            request.get(flag)
            for flag in (
                "isSystemInitiated",
                "isHidden",
                "hiddenFromTranscript",
                "requestHiddenFromTranscript",
            )
        )
        automated = request.get("requestSource") in ("agentMerge", "artifactIntegration")
        if not hidden and not delegated and not automated:
            message = request.get("message")
            prompt = _text(message) or _text(_obj(message).get("text"))
            if prompt.strip():
                session.turns.append(Turn("user", prompt, at))
            else:
                session.malformed += 1
        _response(request, session, at)
    session.partial = bool(session.malformed)
    return session
