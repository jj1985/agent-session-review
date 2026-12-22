"""Heuristics flag candidates, never infer intent or declare a task successful."""

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256

from .model import Session


def alias(prefix: str, value: str) -> str:
    # Stable handles for local lookup. Pseudonyms are not anonymization.
    return prefix + "-" + sha256((prefix + "\0" + value).encode("utf-8", "replace")).hexdigest()[:12]


def day(value: str) -> str | None:
    if not value:
        return None
    try:
        stamp = datetime.fromisoformat(value)
        stamp = stamp if stamp.tzinfo else stamp.replace(tzinfo=UTC)
        return stamp.astimezone(UTC).date().isoformat()
    except (ValueError, OverflowError):
        return None


@dataclass(frozen=True)
class Rule:
    title: str
    owner: str
    observation: str
    action: str
    metric: str


RULES = {
    "retry": Rule(
        "Repeated tool failures",
        "Copilot",
        "The same named action and input failed at least twice in one session.",
        "After a second failure, inspect the first error and change one assumption before retrying. "
        "Automate a preflight only if the same prerequisite is missing across tasks.",
        "Repeated failed actions per session with tool results.",
    ),
    "claim": Rule(
        "Completion after a failed check",
        "Copilot",
        "A completion phrase followed a failed check with no observed successful rerun.",
        "Report each failed or unrun check explicitly. Require a recorded passing result before "
        "claiming verification. Inspect the exchange for acknowledged failures or an external rerun.",
        "Unsupported completion claims confirmed by manual review.",
    ),
    "redirect": Rule(
        "Course corrections",
        "Joint review",
        "A later user message suggests a correction or an unresolved issue.",
        "Check the first request and standing instructions. If a constraint was already present, "
        "have Copilot check it against the final diff. Separate changed requirements from mistakes.",
        "Avoidable corrections per comparable task.",
    ),
    "scope": Rule(
        "A boundary appeared later",
        "Your requests",
        "An apparent correction introduced a scope marker absent from the first request.",
        "If this was a real omission, add one boundary up front. Try “Change only the parser. "
        "Keep the public API stable and list other cleanup separately.”",
        "Tasks requiring an extra turn to narrow scope.",
    ),
    "brief": Rule(
        "An ambiguous opening request",
        "Your requests",
        "The first request was a generic directive. Selection or prior context may explain it.",
        "Name the observed behavior and expected outcome. Try “Fix the empty result on a blank "
        "filter. Confirm with the existing regression test.” Skip details already visible to Copilot.",
        "Clarification turns before the first useful action.",
    ),
    "recover": Rule(
        "A failed action later passed",
        "Preserve",
        "A tool action succeeded after the same action failed.",
        "Check what changed between attempts. Preserve a useful fix as a short troubleshooting "
        "step or a failing-then-passing regression test. A successful retry alone is weak evidence.",
        "Comparable tasks with a verified recovery.",
    ),
    "check": Rule(
        "Recorded checks passed",
        "Preserve",
        "A recognizable test, lint or build action returned a success status.",
        "Keep the relevant check as the acceptance step for this workflow. Inspect the test scope "
        "before inferring correctness.",
        "Relevant checks passed independently.",
    ),
}

CORRECTION = re.compile(
    r"\b(?:still (?:broken|failing|fails|doesn'?t|not working|wrong)|same (?:error|failure|problem)|"
    r"not what i (?:asked|meant)|i (?:already )?(?:asked|said|told you)|you (?:missed|ignored)|"
    r"that(?:'s| is) (?:wrong|incorrect)|undo (?:that|this)|revert (?:that|this)|try again)\b|^no[,! ]"
)
BOUNDARY = re.compile(r"\b(?:only|do not|don'?t|must not|without|avoid|never|preserve|leave .{1,30} alone)\b")
BRIEF = re.compile(
    r"(?:please )?(?:fix|do|change|improve|update|clean up|make) (?:this|it|that)(?: work)?[.!?]*"
)
DONE = re.compile(
    r"^(?:done|fixed|completed|all set)\b|\b(?:all tests pass(?:ed)?|everything works|all checks passed)\b"
)
# Match a command at the executable position, never keywords in prose, paths or branch names.
CHECK = re.compile(
    r"^(?:(?:uv|poetry|pipenv) run |npx |pnpm exec )?"
    r"(?:[^\s]*[/\\])?(?:"
    r"(?:(?:python[\d.]*|py)(?:\.exe)?(?: -(?:[\d.]+|[bisu])){0,3} -m )?"
    r"(?:(?:pytest|unittest|mypy|compileall)(?:\.exe)?|ruff(?:\.exe)? check)"
    r"|(?:jest|vitest|eslint|tsc|ctest)(?:\.cmd)?"
    r"|(?:npm|pnpm|yarn|bun)(?:\.cmd)? (?:run )?(?:test|lint|check|typecheck|build)(?::[\w-]+)?"
    r"|(?:go|dotnet|cargo|make|gradlew?|mvn) (?:test|build|check|lint|verify|clippy)"
    r"|node --test"
    r")(?: |$)"
)


def _is_check(tool: str, command: str) -> bool:
    if tool.lower() in {"run_tests", "runtests"}:
        return True
    # A successful shell chain does not reliably give us the check's exit status.
    command = command.strip()
    if any(part in command for part in ("\n", ";", "&&", "|")):
        return False
    if {"--help", "-h", "--version", "--dry-run", "--collect-only"}.intersection(command.split()):
        return False
    return bool(CHECK.match(normalize(command)))


TASKS = (
    ("Debugging", r"fix|bug|debug|broken|crash|regression|fails?|error"),
    ("Reviews", r"review|audit|inspect"),
    ("Testing", r"tests?|testing|coverage|validate|verify"),
    ("Documentation", r"docs?|document|documentation|readme"),
    ("Refactoring", r"refactor|simplify|clean up|restructure"),
    ("Investigation", r"why|explain|investigate|research|compare|analyze"),
    ("Implementation", r"implement|build|add|create|integrate|develop"),
)


def normalize(text: str) -> str:
    return " ".join(text.lower().replace("’", "'").split())


def analyze(session: Session) -> dict:
    """Project an untrusted transcript into fixed labels, counts and anonymous handles."""
    first = ""
    first_turn = 0
    user_count = tool_count = failures = known = 0
    hits: dict[str, list[int]] = {}
    errors: dict[str, list[int]] = {}
    failed: dict[str, int] = {}
    pending_checks: dict[str, int] = {}
    for index, turn in enumerate(session.turns, 1):
        if turn.role == "user":
            text = normalize(turn.text)
            if not text:
                continue
            user_count += 1
            if user_count == 1:
                first, first_turn = text, index
                if not session.parent and BRIEF.fullmatch(first):
                    hits["brief"] = [index]
            elif not session.parent and CORRECTION.search(text):
                hits.setdefault("redirect", [first_turn, index])
                if BOUNDARY.search(text) and not BOUNDARY.search(first):
                    hits.setdefault("scope", [first_turn, index])
        elif turn.role == "tool":
            tool_count += 1
            if turn.failed is None:
                continue
            known += 1
            failures += int(turn.failed)
            if turn.failed and turn.error_category:
                errors.setdefault(turn.error_category, []).append(index)
            action = " ".join(turn.text.split())
            check = _is_check(turn.tool, turn.text)
            if not action:
                if check and not turn.failed:
                    hits.setdefault("check", [index])
                continue  # a tool name alone cannot identify the operation
            key = alias("action", turn.tool + "\0" + action)
            if turn.failed:
                if key in failed:
                    hits.setdefault("retry", [failed[key], index])
                failed[key] = index
                if check:
                    pending_checks[key] = index
            else:
                if key in failed:
                    hits.setdefault("recover", [failed.pop(key), index])
                if check:
                    hits.setdefault("check", [index])
                    pending_checks.pop(key, None)
        elif turn.role == "assistant" and pending_checks and DONE.search(normalize(turn.text)):
            hits.setdefault("claim", [max(pending_checks.values()), index])

    task = next((label for label, words in TASKS if re.search(r"\b(?:" + words + r")\b", first)), "Other")
    stamp = day(session.started) or next((d for t in session.turns if (d := day(t.at))), None)
    return {
        "id": alias("s", session.id),
        "source": session.source,
        "project": alias("p", session.project) if session.project else "unknown",
        "date": stamp,
        "parent": alias("s", session.parent) if session.parent else None,
        "partial": session.partial or bool(session.malformed),
        "malformed": session.malformed,
        "task": task,
        "prompts": user_count if not session.parent else 0,
        "tools": tool_count,
        "known_results": known,
        "failures": failures,
        "signals": hits,
        "errors": errors,
    }
