"""Look for reusable procedures without publishing prompt or command hashes."""

from collections import defaultdict

from .model import Session
from .signals import _is_check, alias, normalize


def stage(name: str, command: str) -> str:
    """Use bounded labels only, even for arbitrary MCP tools."""
    if _is_check(name, command):
        return "check"
    name = name.lower()
    if name in ("view", "read", "read_file", "list_dir", "ls", "open_file", "get_file"):
        return "read"
    if name in ("rg", "glob", "grep", "search", "file_search", "semantic_search"):
        return "search"
    if name in (
        "edit",
        "create",
        "write",
        "edit_file",
        "apply_patch",
        "replace_string_in_file",
        "multi_replace_string_in_file",
        "create_file",
    ):
        return "edit"
    if name in ("task", "runsubagent", "run_subagent"):
        return "delegate"
    if name in ("bash", "shell", "powershell", "run_in_terminal", "terminal"):
        return "shell"
    return "other"


def fingerprint(session: Session) -> tuple[str, tuple[str, ...]]:
    """Temporary join key for matching repeated openings and operation sequences."""
    opening = next((normalize(t.text) for t in session.turns if t.role == "user" and t.text.strip()), "")
    key = alias("opening", opening) if len(opening) >= 12 else ""
    steps = []
    for turn in session.turns:
        if turn.role == "tool":
            action = stage(turn.tool, turn.text)
            if not steps or steps[-1] != action:
                steps.append(action)
    return key, tuple(steps)


def candidates(rows: list[dict], fingerprints: dict) -> list[dict]:
    groups = defaultdict(list)
    for row in rows:
        key, steps = fingerprints[row["id"]]
        if key:
            groups[("opening", key)].append(row)
        if len(set(steps) - {"other"}) >= 3 and len(steps) <= 12:
            groups[("procedure", (row["task"], steps))].append(row)

    result = []
    for (kind, key), group in groups.items():
        if len(group) < 2:
            continue
        procedure = " → ".join(key[1]) if kind == "procedure" else "Same opening request"
        result.append(
            {
                "pattern": procedure,
                "task": group[0]["task"],
                "sessions": len(group),
                "evidence": [row["id"] for row in group],
                "projects": len({row["project"] for row in group} - {"unknown"}),
                "checks": sum("check" in row["signals"] for row in group),
                "action": (
                    "Compare the inputs and exceptions. Draft a reusable request template if "
                    "the intended outcomes match."
                    if kind == "opening"
                    else "Check the order and results in each example. Test an on-demand skill with "
                    "one trigger, necessary inputs and a verification step."
                ),
            }
        )
    return sorted(result, key=lambda group: -group["sessions"])
