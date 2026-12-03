#!/usr/bin/env python3
"""Deterministic debugging evidence log and 2-fail circuit-breaker for Specra-Debug."""

from __future__ import annotations

import argparse
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_FILE = Path(".specra-debug.md")
CONSECUTIVE_FAIL_LIMIT = 2

REQUIRED_SECTIONS = (
    "Bug Slug",
    "Symptom & Reproduction Command",
    "Baseline Failure Evidence",
    "Attempt Log",
    "Confirmed Root Cause",
    "Regression Test",
)

CLOSE_REQUIRED_SECTIONS = (
    "Symptom & Reproduction Command",
    "Confirmed Root Cause",
    "Regression Test",
)

PLACEHOLDER_RE = re.compile(r"\b(?:TBD|TODO)\b", re.IGNORECASE)
ATTEMPT_RESULT_RE = re.compile(r"\*\*Result:\*\*\s*`(fail|pass)`", re.IGNORECASE)


def init_session(slug: str, session_file: Path) -> int:
    """Create a structured debugging evidence log."""
    session_file.parent.mkdir(parents=True, exist_ok=True)
    content = (
        f"# Debug Session: {slug}\n\n"
        f"## Bug Slug\n{slug}\n\n"
        "## Symptom & Reproduction Command\nTBD\n\n"
        "## Baseline Failure Evidence\nTBD\n\n"
        "## Attempt Log\n_No attempts logged yet._\n\n"
        "## Confirmed Root Cause\nTBD\n\n"
        "## Regression Test\nTBD\n"
    )
    session_file.write_text(content, encoding="utf-8")
    print(f"OK: Initialized debug session '{slug}' at '{session_file}'.")
    return 0


def parse_sections(text: str) -> dict[str, list[str]]:
    """Parse level-2 Markdown sections into a mapping of title -> lines."""
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in text.splitlines():
        m = re.match(r"^\s*##\s+(.+?)\s*$", line)
        if m:
            current = m.group(1).strip()
            sections.setdefault(current, [])
            continue
        if current is not None:
            sections[current].append(line)
    return sections


def log_attempt(
    session_file: Path, hypothesis: str, result: str, evidence: str
) -> int:
    """Append a numbered attempt to Attempt Log and enforce 2-fail circuit breaker."""
    if not session_file.is_file():
        print(f"ERROR: Debug session file not found: {session_file}", file=sys.stderr)
        return 1

    text = session_file.read_text(encoding="utf-8")
    sections = parse_sections(text)
    if "Attempt Log" not in sections:
        print(f"ERROR: Missing '## Attempt Log' section in {session_file}", file=sys.stderr)
        return 1

    existing_results = [
        m.group(1).lower()
        for line in sections["Attempt Log"]
        for m in [ATTEMPT_RESULT_RE.search(line)]
        if m
    ]
    attempt_num = len(existing_results) + 1
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    entry = (
        f"- **Attempt {attempt_num}** [{timestamp}] | **Result:** `{result}` "
        f"| **Hypothesis:** {hypothesis} | **Evidence:** {evidence}"
    )

    new_lines: list[str] = []
    in_attempt_log = False
    inserted = False
    for line in text.splitlines():
        if re.match(r"^\s*##\s+Attempt Log\s*$", line):
            in_attempt_log = True
            new_lines.append(line)
            continue
        if in_attempt_log and re.match(r"^\s*##\s+", line):
            new_lines.append(entry)
            new_lines.append("")
            in_attempt_log = False
            inserted = True
        if in_attempt_log and line.strip() == "_No attempts logged yet._":
            continue
        if in_attempt_log and not line.strip():
            continue
        new_lines.append(line)

    if in_attempt_log and not inserted:
        new_lines.append(entry)

    session_file.write_text("\n".join(new_lines).rstrip() + "\n", encoding="utf-8")

    all_results = existing_results + [result.lower()]
    consecutive_fails = 0
    for r in reversed(all_results):
        if r == "fail":
            consecutive_fails += 1
        else:
            break

    if consecutive_fails >= CONSECUTIVE_FAIL_LIMIT:
        print(
            f"CIRCUIT BREAKER TRIGGERED: {consecutive_fails} consecutive failed fix attempts recorded.\n"
            "STOP editing code immediately. Revert speculative changes, re-isolate data flow,\n"
            "and verify a fresh root-cause hypothesis before attempting another edit.",
            file=sys.stderr,
        )
        return 2

    print(f"OK: Logged Attempt {attempt_num} ({result}) to '{session_file}'.")
    return 0


def verify_close(session_file: Path) -> int:
    """Verify required debugging evidence and a passing latest attempt before closing."""
    if not session_file.is_file():
        print(f"ERROR: Debug session file not found: {session_file}", file=sys.stderr)
        return 1

    text = session_file.read_text(encoding="utf-8")
    sections = parse_sections(text)
    errors: list[str] = []

    for req in CLOSE_REQUIRED_SECTIONS:
        if req not in sections:
            errors.append(f"Missing required section: '{req}'")
            continue
        body = "\n".join(sections[req]).strip()
        if not body:
            errors.append(f"Section '{req}' is empty.")
        elif PLACEHOLDER_RE.search(body):
            errors.append(f"Section '{req}' still contains TBD/TODO placeholder.")

    attempt_lines = sections.get("Attempt Log", [])
    results = [
        m.group(1).lower()
        for line in attempt_lines
        for m in [ATTEMPT_RESULT_RE.search(line)]
        if m
    ]
    if not results:
        errors.append("Attempt Log has no recorded attempts.")
    elif results[-1] != "pass":
        errors.append(f"Latest attempt result is '{results[-1]}'; must be 'pass' before closing.")

    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 1

    print(f"OK: Debug session '{session_file}' verified ready to close.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build CLI argument parser for debug_session.py."""
    parser = argparse.ArgumentParser(
        description="Specra-Debug deterministic evidence log and circuit-breaker."
    )
    parser.add_argument("--init", metavar="SLUG", help="Initialize a debug session log for BUG SLUG.")
    parser.add_argument("--file", type=Path, default=DEFAULT_FILE, help="Debug session file path (default: .specra-debug.md).")
    parser.add_argument("--log-attempt", action="store_true", help="Log a fix attempt.")
    parser.add_argument("--hypothesis", help="Hypothesis tested in this attempt.")
    parser.add_argument("--result", choices=("fail", "pass"), help="Outcome of this attempt.")
    parser.add_argument("--evidence", help="Observed command/test output for this attempt.")
    parser.add_argument("--verify-close", action="store_true", help="Verify evidence completeness before claiming bug is fixed.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.init:
        return init_session(args.init, args.file)

    if args.log_attempt:
        if not (args.hypothesis and args.result and args.evidence):
            parser.error("--log-attempt requires --hypothesis, --result, and --evidence")
        return log_attempt(args.file, args.hypothesis, args.result, args.evidence)

    if args.verify_close:
        return verify_close(args.file)

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
