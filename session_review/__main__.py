"""Command line entry point. No network clients, credentials or remote model calls."""

import argparse
import sys
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from . import __version__
from .demo import populate
from .discovery import discover, read_file
from .report import write_reports
from .review import review
from .signals import alias, day
from .transcript import print_transcripts
from .workflows import stage


def _input(value: str) -> Path:
    if not value.strip():
        raise argparse.ArgumentTypeError("Supply an explicit input path")
    return Path(value)


def _date(s: str) -> str:
    return date.fromisoformat(s).isoformat()


def parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(prog="session-review", description="Review GitHub Copilot history locally.")
    cli.add_argument("--version", action="version", version=__version__)
    sub = cli.add_subparsers(dest="command", required=True)
    for mode, description in (
        ("doctor", "Count candidate files without reading their contents"),
        ("demo", "Build a report from artificial data only"),
        ("scan", "Review all retained sessions in the selected locations"),
        ("locate", "Print a private local path for a report reference"),
        ("trace", "Show numbered events for one session without transcript content"),
        ("transcript", "Print sensitive conversation text for specified session IDs as JSON Lines"),
    ):
        cmd = sub.add_parser(mode, help=description, description=description)
        if mode != "demo":
            cmd.add_argument(
                "--input",
                action="append",
                type=_input,
                default=[],
                metavar="PATH",
                help="Replace defaults with a file or directory. Repeat to merge sources.",
            )
            cmd.add_argument("--chronicle", action="store_true", help="Include closed session-store.db files")
        if mode in ("demo", "scan"):
            cmd.add_argument(
                "--output", type=Path, help="New directory outside Git (default ~/.session-review/reports)"
            )
        if mode == "scan":
            cmd.add_argument(
                "--since", type=_date, metavar="YYYY-MM-DD", help="First UTC start date, inclusive"
            )
            cmd.add_argument(
                "--until", type=_date, metavar="YYYY-MM-DD", help="Last UTC start date, inclusive"
            )
            cmd.add_argument("--cloud-list", type=Path, help="Private gh agent-task list JSON inventory only")
            cmd.add_argument("--previous", type=Path, help="Compare rates with a private summary.json")
            cmd.add_argument(
                "--strict", action="store_true", help="Exit 1 on partial inputs after writing the report"
            )
        if mode in ("trace", "locate"):
            cmd.add_argument("reference", help="An s- or f- reference from the report")
        if mode == "transcript":
            cmd.epilog = (
                "Use only authorized session aliases. Repeat the scan's --input and --chronicle options. "
                "Each end marker gives emitted and total_events. Tool entries omit raw commands and output. "
                "Messages may contain secrets. Use trace for labels only."
            )
            cmd.add_argument(
                "references", nargs="+", metavar="ID", help="Session alias from the report (s-...)"
            )
            cmd.add_argument("--from-event", type=int, default=1, help="First normalized event, inclusive")
            cmd.add_argument("--to-event", type=int, help="Last normalized event, inclusive")
    return cli


def _run(args) -> int:
    if args.command == "demo":
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            populate(root)
            data, _ = review(discover([root]))
        data["demo"] = True
    else:
        if args.command == "transcript" and (
            args.from_event < 1 or (args.to_event is not None and args.to_event < args.from_event)
        ):
            print("Use an increasing event range starting at 1 or later.", file=sys.stderr)
            return 2
        inventory = discover(args.input, args.chronicle)
        if args.command == "transcript":
            return print_transcripts(inventory, args.references, args.from_event, args.to_event)
        if args.command == "doctor":
            print(f"{len(inventory.files)} candidate files, {len(inventory.problems)} discovery issues.")
            for kind, count in sorted(Counter(k for k, _ in inventory.files).items()):
                print(f"  {kind}  {count}")
            print("No session content read. Optional default locations absent:", inventory.missing_defaults)
            return 0 if inventory.files and not inventory.problems else 1
        if args.command in ("trace", "locate"):
            _, locations = review(inventory)
            path = locations.get(args.reference)
            if not path:
                print(
                    "Reference unavailable. Repeat the original input and Chronicle options.", file=sys.stderr
                )
                return 1
            if args.command == "trace":
                if not args.reference.startswith("s-"):
                    print("Trace needs a session reference.", file=sys.stderr)
                    return 1
                kind = next(kind for kind, item in inventory.files if item == path)
                for session in read_file(kind, path):
                    if alias("s", session.id) != args.reference:
                        continue
                    for number, event in enumerate(session.turns, 1):
                        label = event.role
                        if event.role == "tool":
                            status = {None: "unknown", True: "failed", False: "passed"}[event.failed]
                            label = f"{stage(event.tool, event.text)} ({status})"
                            if event.error_category:
                                label += " · " + event.error_category
                        print(f"#{number:<5} {day(event.at) or 'undated':<11} {label}")
                    return 0
                return 1
            # Escape control characters embedded in filenames even on a local terminal.
            print("Private source:", repr(str(path)))
            return 0
        if args.since and args.until and args.since > args.until:
            raise ValueError("Date order")
        data, _ = review(inventory, args.since, args.until, args.cloud_list, args.previous)
    tag = "demo" if args.command == "demo" else "scan"
    name = datetime.now(UTC).strftime(f"{tag}-%Y%m%dT%H%M%S-%fZ")
    dest = args.output or Path.home() / ".session-review" / "reports" / name
    write_reports(data, dest)
    coverage = data["coverage"]
    print(
        f"{coverage['included']} sessions, {coverage['partial']} partial, "
        f"{len(data['problems'])} input issues. No model calls."
    )
    print("Private report:", dest.expanduser().absolute() / "report.html")
    if not coverage["included"]:
        print("No local sessions in scope. Check inputs, formats and date range.", file=sys.stderr)
        return 1
    if getattr(args, "strict", False) and (data["problems"] or coverage["partial"]):
        return 1
    return 0


def main(argv=None) -> int:
    args = parser().parse_args(argv)
    try:
        return _run(args)
    except FileExistsError:
        print("Output already exists. Choose a fresh directory.", file=sys.stderr)
    except (OSError, ValueError, RecursionError, OverflowError):
        print(
            "Check the inputs, date order, comparison file and output permissions. "
            "Use a new output folder outside Git.",
            file=sys.stderr,
        )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
