"""Map known failed-tool diagnostics to fixed labels. Never retain excerpts."""

import re
from collections import defaultdict

# Order specific causes before generic ones. One failed call contributes at most one label.
_RULES = {
    "Missing dependency": (
        (
            r"\b(?:ModuleNotFoundError|ERR_MODULE_NOT_FOUND|MODULE_NOT_FOUND|no module named|"
            r"cannot find (?:module|package)|could not resolve dependency|no matching distribution found)\b"
        ),
        (
            "Compare the active environment and lockfile in two cases. If the same dependency is missing, "
            "have Copilot check the documented setup before running tests."
        ),
    ),
    "Command unavailable": (
        (
            r"\b(?:command not found|CommandNotFoundException|is not recognized as (?:an? |the name)|"
            r"executable file not found|unknown command)\b"
        ),
        (
            "Verify the required executable and shell in the target environment. Record the supported "
            "invocation in the project instructions if the same setup problem recurs."
        ),
    ),
    "Access denied": (
        (
            r"\b(?:permission denied|access (?:is )?denied|EACCES|EPERM|PermissionError|unauthorized|"
            r"authentication failed|insufficient permissions)\b"
        ),
        (
            "Check the intended operation and authorization. Have Copilot report a blocked step promptly "
            "and avoid repeated attempts or broader permissions."
        ),
    ),
    "Missing file or directory": (
        (
            r"\b(?:ENOENT|FileNotFoundError|no such file or directory|cannot find path|"
            r"the system cannot find the (?:file|path) specified)\b"
        ),
        (
            "Check the working directory and required inputs. Compare the path assumptions with a "
            "successful run before adding a file check."
        ),
    ),
    "Rate limit": (
        r"\b(?:rate limit exceeded|too many requests|rate_limit_exceeded|HTTP (?:error )?429)\b",
        "Check the service limit and request volume. Respect the retry window and avoid duplicate calls.",
    ),
    "Timeout or connection failure": (
        (
            r"\b(?:ETIMEDOUT|ECONNRESET|ECONNREFUSED|TimeoutError|timed out|connection refused|"
            r"could not resolve host|temporary failure in name resolution)\b"
        ),
        (
            "Compare the service and timing across incidents. Distinguish a slow operation from a "
            "connection failure before changing timeouts or retry behavior."
        ),
    ),
    "Assertion failure": (
        r"\b(?:AssertionError|assertion failed|failed asserting that)\b",
        (
            "Check expected and actual behavior against the requirement. Preserve the failing case as a "
            "regression test if it captures a real bug."
        ),
    ),
}
_PATTERNS = [(label, re.compile(pattern, re.IGNORECASE)) for label, (pattern, _) in _RULES.items()]


def _messages(value: object, depth: int = 0):
    if depth > 3:
        return
    if isinstance(value, str):
        # Long output often has a summary at the end. Bound work per field.
        yield value if len(value) <= 8192 else value[:4096] + "\n" + value[-4096:]
    elif isinstance(value, list):
        for item in value[:8]:
            yield from _messages(item, depth + 1)
    elif isinstance(value, dict):
        for key in ("message", "code", "stderr", "error", "content", "text", "value", "output", "stdout"):
            if key in value:
                yield from _messages(value[key], depth + 1)


def classify(*diagnostics: object) -> str:
    """Inspect only fields from a confirmed failure. Never use user or command text."""
    for value in diagnostics:
        for message in _messages(value):
            for category, pattern in _PATTERNS:
                if pattern.search(message):
                    return category
    return ""


def recurring(roots: list[dict]) -> list[dict]:
    grouped = defaultdict(list)
    for row in roots:
        for category, events in row["errors"].items():
            grouped[category].append({"id": row["id"], "events": events})
    return [
        {
            "category": category,
            "affected": len(evidence),
            "action": _RULES[category][1],
            "evidence": evidence,
        }
        for category, evidence in sorted(grouped.items(), key=lambda item: -len(item[1]))
        if len(evidence) >= 2
    ]
