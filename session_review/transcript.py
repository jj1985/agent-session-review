"""Explicitly requested conversation text goes only to stdout, never to scanner reports."""

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

from .discovery import Inventory, read_file
from .model import Session
from .review import review
from .signals import alias
from .workflows import stage


def _emit(session: Session, sid: str, first: int, last: int | None) -> None:
    """Keep the same numbering as trace. Escape control sequences and embedded newlines."""
    common = {"id": sid, "source": session.source, "partial": session.partial or bool(session.malformed)}
    emitted = 0
    for number, turn in enumerate(session.turns, 1):
        if number < first:
            continue
        if last is not None and number > last:
            break
        row = {**common, "event": number, "role": turn.role}
        if turn.role in {"user", "assistant"}:
            row["text"] = turn.text
        elif turn.role == "tool":
            # Tool text holds the command. Only emit the fixed labels used by trace.
            row["stage"] = stage(turn.tool, turn.text)
            row["status"] = {None: "unknown", True: "failed", False: "passed"}[turn.failed]
            if turn.error_category:
                row["error_category"] = turn.error_category
        print(json.dumps(row, ensure_ascii=True))
        emitted += 1
    print(json.dumps({**common, "role": "end", "emitted": emitted, "total_events": len(session.turns)}))


def print_transcripts(inventory: Inventory, references: list[str], first: int, last: int | None) -> int:
    """Resolve a batch once using the scanner's duplicate selection and scope by session, even in SQLite."""
    wanted = set(references)
    if not wanted or any(not re.fullmatch(r"s-[a-f0-9]{12}", sid) for sid in wanted):
        print("Supply session aliases from the report (s-...).", file=sys.stderr)
        return 1
    _, locations = review(inventory)
    grouped: dict[Path, set[str]] = defaultdict(set)
    for sid in wanted:
        if sid in locations:
            grouped[locations[sid]].add(sid)

    for kind, path in inventory.files:
        if path not in grouped:
            continue
        try:
            sessions = read_file(kind, path)
        except (OSError, ValueError, OverflowError, RecursionError):
            # A writer may reopen a database or rotate an event file after discovery.
            continue
        for session in sessions:
            sid = alias("s", session.id)
            if sid in grouped[path] and sid in wanted:
                _emit(session, sid, first, last)
                wanted.remove(sid)
    if wanted:
        print(f"{len(wanted)} session(s) unavailable. Check source and Chronicle options.", file=sys.stderr)
        return 1
    return 0
