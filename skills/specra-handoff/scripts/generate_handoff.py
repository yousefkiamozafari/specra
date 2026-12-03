#!/usr/bin/env python3
"""Generate a clean Markdown session handoff snapshot from current git state."""

from __future__ import annotations

import argparse
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

TEMPLATE_PATH = Path(__file__).resolve().parents[1] / "templates" / "handoff-template.md"


def run_git(args: list[str]) -> subprocess.CompletedProcess[str]:
    """Run a git command and capture output without raising."""
    return subprocess.run(
        ["git", *args],
        capture_output=True,
        text=True,
        check=False,
    )


def collect_git_snapshot() -> dict[str, str]:
    """Collect branch, recent commits, status, and diff stat with non-git fallback."""
    inside = run_git(["rev-parse", "--is-inside-work-tree"])
    if inside.returncode != 0:
        fallback = "Not a git repository"
        return {
            "branch": fallback,
            "recent_commits": fallback,
            "git_status": fallback,
            "diff_stat": fallback,
        }

    def query(args: list[str], empty_msg: str) -> str:
        res = run_git(args)
        if res.returncode != 0:
            return empty_msg
        output = res.stdout.rstrip()
        return output if output else empty_msg

    return {
        "branch": query(["rev-parse", "--abbrev-ref", "HEAD"], "(detached or unborn HEAD)"),
        "recent_commits": query(["log", "-n", "5", "--oneline"], "(no commits yet)"),
        "git_status": query(["status", "--short"], "(clean working tree)"),
        "diff_stat": query(["diff", "--stat"], "(no unstaged diff)"),
    }


def render_handoff() -> str:
    """Render the handoff Markdown using templates/handoff-template.md."""
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    snapshot = collect_git_snapshot()
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    return template.format(timestamp=timestamp, **snapshot)


def build_parser() -> argparse.ArgumentParser:
    """Build CLI argument parser for generate_handoff.py."""
    parser = argparse.ArgumentParser(
        description="Generate a Specra-Handoff Markdown snapshot."
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("HANDOFF.md"),
        help="Output Markdown file path (default: HANDOFF.md).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print rendered handoff to stdout without writing a file.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    rendered = render_handoff()

    if args.dry_run:
        print(rendered)
        return 0

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(rendered, encoding="utf-8")
    print(f"OK: Wrote handoff snapshot to '{args.output}'.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
