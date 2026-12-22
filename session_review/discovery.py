"""Discover known Copilot stores without searching arbitrary directories by default."""

import json
import os
import stat
import sys
from dataclasses import dataclass, field
from pathlib import Path

from .copilot import parse_cli, read_chronicle
from .model import Session
from .vscode import parse_vscode


@dataclass
class Inventory:
    files: list[tuple[str, Path]] = field(default_factory=list)
    problems: list[tuple[str, Path]] = field(default_factory=list)
    missing_defaults: int = 0


def default_roots(chronicle: bool) -> list[Path]:
    home = Path.home()
    copilot = Path(os.environ.get("COPILOT_HOME") or home / ".copilot")
    roots = [copilot / name for name in ("session-state", "history-session-state")]
    if chronicle:
        roots.append(copilot / "session-store.db")
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or home / "AppData/Roaming")
    elif sys.platform == "darwin":
        base = home / "Library/Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
    users = [base / editor / "User" for editor in ("Code", "Code - Insiders")]
    users.extend(home / server / "data/User" for server in (".vscode-server", ".vscode-server-insiders"))
    for user in users:
        roots.extend(
            [
                user / "workspaceStorage",
                user / "globalStorage/emptyWindowChatSessions",
                user / "globalStorage/transferredChatSessions",
                user / "GitHub.copilot-chat/transcripts",
            ]
        )
    return roots


def _linked(path: Path) -> bool:
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def discover(inputs: list[Path], chronicle: bool = False) -> Inventory:
    """Explicit files override default discovery. Links and junctions are never followed."""
    inv = Inventory()
    seen: set[Path] = set()
    chats = {"chatsessions", "emptywindowchatsessions", "transferredchatsessions"}

    def add(path: Path, direct: bool) -> None:
        if path in seen:
            return
        name = path.name.lower()
        parent = path.parent.name.lower()
        if name == "session-store.db" and chronicle:
            kind = "chronicle"
        elif name == "events.jsonl" or (parent == "transcripts" and name.endswith(".jsonl")):
            kind = "cli"
        elif path.suffix.lower() in (".json", ".jsonl") and (parent in chats or direct):
            kind = "vscode"
            if direct and parent not in chats and name.endswith(".jsonl"):
                kind = "detect"
        elif direct or (parent in chats and name.endswith((".zst", ".gz"))):
            inv.problems.append(("unsupported", path))
            return
        else:
            return
        seen.add(path)
        if _linked(path) or not path.is_file():
            inv.problems.append(("skipped-link-or-special-file", path))
            return
        inv.files.append((kind, path))

    def onerror(err: OSError) -> None:
        inv.problems.append(("directory-unreadable", Path(err.filename or ".")))

    for item in inputs or default_roots(chronicle):
        root = item.expanduser().absolute()
        try:
            if _linked(root):
                inv.problems.append(("skipped-link-or-special-file", root))
                continue
            if not root.is_dir():
                add(root, bool(inputs))
                continue
            for folder, dirs, files in os.walk(root, onerror=onerror, followlinks=False):
                base = Path(folder)
                keep = []
                for name in sorted(dirs):
                    if name in (".git", "node_modules", ".venv", ".session-review"):
                        continue
                    # A workspace contains many unrelated extension caches.
                    if base.parent.name == "workspaceStorage" and name.lower() not in (
                        "chatsessions",
                        "github.copilot-chat",
                    ):
                        continue
                    path = base / name
                    try:
                        if _linked(path):
                            inv.problems.append(("skipped-link-or-special-file", path))
                        else:
                            keep.append(name)
                    except OSError as err:
                        onerror(err)
                dirs[:] = keep
                for name in sorted(files):
                    try:
                        add(base / name, False)
                    except OSError:
                        inv.problems.append(("unreadable", base / name))
        except FileNotFoundError:
            if inputs:
                inv.problems.append(("missing-input", root))
            else:
                inv.missing_defaults += 1
        except OSError as err:
            onerror(err)
    return inv


def read_file(kind: str, path: Path) -> list[Session]:
    if kind == "chronicle":
        return read_chronicle(path)
    if kind == "detect":
        # Find the first usable envelope. The parser reopens the file and accounts
        # for damaged records, including invalid UTF-8 before the first event.
        with path.open("rb") as fh:
            for line in fh:
                try:
                    item = json.loads(line)
                except (ValueError, RecursionError):
                    continue
                if isinstance(item, dict) and ("kind" in item or "type" in item):
                    kind = "vscode" if "kind" in item else "cli"
                    break
            else:
                raise ValueError("Unrecognized session format")
    return [parse_cli(path) if kind == "cli" else parse_vscode(path)]
