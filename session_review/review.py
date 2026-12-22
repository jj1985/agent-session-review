"""Build a content-free report, with traceability back to the local source."""

import json
from collections import Counter
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from .discovery import Inventory, read_file
from .errors import recurring
from .signals import RULES, alias, analyze
from .workflows import candidates, fingerprint


def _cloud(path: Path) -> set[str]:
    with path.open(encoding="utf-8-sig") as stream:
        data = json.load(stream)
    if not isinstance(data, list) or any(not isinstance(row, dict) for row in data):
        raise ValueError("Expected an array of GitHub task records")
    result = set()
    for row in data:
        if not isinstance(row.get("id"), str) or not row["id"]:
            raise ValueError("Missing cloud task ID")
        result.add(alias("s", row["id"]))
    return result


def _quality(row: dict) -> tuple:
    # Prefer a readable full record to a Chronicle excerpt. Never splice distinct event streams.
    return (
        row["prompts"] + row["tools"] > 0,
        row["source"] != "chronicle",
        row["prompts"],
        row["known_results"],
        row["tools"],
        not row["partial"],
    )


def _findings(roots: list[dict]) -> list[dict]:
    findings = []
    for code, rule in RULES.items():
        hits = [r for r in roots if code in r["signals"]]
        if not hits:
            continue
        tasks = {r["task"] for r in hits} - {"Other"}
        comparison = next(
            (
                r["id"]
                for r in roots
                if r["task"] in tasks
                and code not in r["signals"]
                and "check" in r["signals"]
                and "redirect" not in r["signals"]
                and "claim" not in r["signals"]
            ),
            None,
        )
        findings.append(
            {
                "code": code,
                **asdict(rule),
                "affected": len(hits),
                "evidence": [{"id": h["id"], "events": h["signals"][code]} for h in hits],
                "comparison": comparison if rule.owner != "Preserve" else None,
            }
        )
    return sorted(findings, key=lambda f: (f["owner"] == "Preserve", -f["affected"]))


def _workflows(roots: list[dict]) -> list[dict]:
    workflows = []
    for task, count in Counter(r["task"] for r in roots).most_common():
        group = [r for r in roots if r["task"] == task]
        workflows.append(
            {
                "task": task,
                "sessions": count,
                "redirected": sum("redirect" in r["signals"] for r in group),
                "checks": sum("check" in r["signals"] for r in group),
                "retries": sum("retry" in r["signals"] for r in group),
            }
        )
    return workflows


def _ledger(rows: list[dict]) -> list[dict]:
    groups = {}
    for row in rows:
        key = (row["source"], row["project"], (row["date"] or "unknown")[:7])
        group = groups.setdefault(
            key,
            {
                "source": key[0],
                "project": key[1],
                "month": key[2],
                "sessions": 0,
                "workers": 0,
                "partial": 0,
                "prompts": 0,
                "tools": 0,
            },
        )
        group["sessions"] += 1
        group["workers"] += bool(row["parent"])
        group["partial"] += row["partial"]
        group["prompts"] += row["prompts"]
        group["tools"] += row["tools"]
    return [groups[k] for k in sorted(groups)]


def _rates(roots: list[dict]) -> dict:
    measurable = [r for r in roots if r["known_results"]]
    return {
        "Redirect wording": [sum("redirect" in r["signals"] for r in roots), len(roots)],
        "Repeated failures": [sum("retry" in r["signals"] for r in measurable), len(measurable)],
        "Recorded check passed": [sum("check" in r["signals"] for r in measurable), len(measurable)],
    }


def previous_rates(path: Path, current: dict) -> dict:
    with path.open(encoding="utf-8-sig") as stream:
        previous = json.load(stream)
    if not isinstance(previous, dict) or previous.get("schema") != 1:
        raise ValueError("Expected a v1 summary")
    rates = previous.get("rates")
    if not isinstance(rates, dict) or not rates:
        raise ValueError("Expected a rates object in the comparison summary")
    result = {}
    for key in current:
        pair = rates.get(key)
        if not (
            isinstance(pair, list)
            and len(pair) == 2
            and all(type(n) is int for n in pair)
            and 0 <= pair[0] <= pair[1]
        ):
            raise ValueError("Invalid comparison data")
        result[key] = pair
    return result


def review(
    inventory: Inventory,
    since: str | None = None,
    until: str | None = None,
    cloud: Path | None = None,
    previous: Path | None = None,
) -> tuple[dict, dict]:
    """Bound transcript memory to one input file at a time. Never return source text."""
    rows: dict[str, dict] = {}
    locations = {}
    fingerprints = {}
    problems = []
    seen = Counter()
    read_count = duplicates = 0

    def record_problem(reason: str, path: Path) -> None:
        handle = alias("f", str(path))
        problems.append({"ref": handle, "reason": reason})
        locations[handle] = path

    for reason, path in inventory.problems:
        record_problem(reason, path)
    for kind, path in inventory.files:
        try:
            sessions = read_file(kind, path)
        except (ValueError, OSError, OverflowError, RecursionError):
            record_problem("chronicle-unavailable" if kind == "chronicle" else "unreadable-or-invalid", path)
            continue
        read_count += 1
        for session in sessions:
            record = analyze(session)
            sid = record["id"]
            seen[session.source] += 1
            if sid in rows:
                duplicates += 1
                if _quality(rows[sid]) >= _quality(record):
                    continue
            rows[sid] = record
            fingerprints[sid] = fingerprint(session)
            locations[sid] = path
    cloud_info = None
    if cloud:
        ids = _cloud(cloud)
        cloud_info = {"listed": len(ids), "same_id_local": len(ids.intersection(rows))}
    undated = sum(not r["date"] for r in rows.values())

    def within(row: dict) -> bool:
        date = row["date"]
        if not date:
            return not (since or until)
        return (not since or date >= since) and (not until or date <= until)

    selected = sorted(
        (r for r in rows.values() if within(r)), key=lambda r: (r["date"] or "", r["id"]), reverse=True
    )
    roots = [r for r in selected if r["prompts"] and not r["parent"]]
    dates = [r["date"] for r in selected if r["date"]]
    rates = _rates(roots)
    coverage = {
        "candidate_files": len(inventory.files),
        "readable_files": read_count,
        "missing_default_paths": inventory.missing_defaults,
        "by_format_before_dedup": dict(seen),
        "duplicates": duplicates,
        "distinct": len(rows),
        "included": len(selected),
        "excluded": len(rows) - len(selected),
        "undated": undated,
        "partial": sum(r["partial"] for r in selected),
        "workers": sum(bool(r["parent"]) for r in selected),
        "roots_with_prompts": len(roots),
        "malformed_records": sum(r["malformed"] for r in selected),
        "prompts": sum(r["prompts"] for r in selected),
        "tools": sum(r["tools"] for r in selected),
        "failed_tools": sum(r["failures"] for r in selected),
        "unknown_results": sum(r["tools"] - r["known_results"] for r in selected),
        "earliest": min(dates, default=None),
        "latest": max(dates, default=None),
        "since": since,
        "until": until,
        "cloud_inventory": cloud_info,
    }
    return {
        "schema": 1,
        "generated": datetime.now(UTC).isoformat(timespec="seconds"),
        "coverage": coverage,
        "problems": problems,
        "workflows": _workflows(roots),
        "candidates": candidates(roots, fingerprints),
        "findings": _findings(roots),
        "recurring_errors": recurring(roots),
        "ledger": _ledger(selected),
        "rates": rates,
        "previous": previous_rates(previous, rates) if previous else None,
        "sessions": selected,
    }, locations
