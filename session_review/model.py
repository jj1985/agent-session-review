"""Transient normalized events. These structures must never be serialized into a report."""

from dataclasses import dataclass, field
from pathlib import Path
from uuid import UUID


def file_identity(path: Path) -> str:
    """Use UUID filenames where available. Scope nameless exports to the source file."""
    candidate = path.parent.name if path.name.lower() == "events.jsonl" else path.stem
    try:
        return str(UUID(candidate))
    except ValueError:
        return "file:" + str(path.absolute())


@dataclass(slots=True)
class Turn:
    role: str
    text: str = ""
    at: str = ""
    tool: str = ""
    failed: bool | None = None
    error_category: str = ""


@dataclass(slots=True)
class Session:
    id: str
    source: str
    project: str = ""
    started: str = ""
    turns: list[Turn] = field(default_factory=list)
    malformed: int = 0
    parent: str = ""
    partial: bool = False
