#!/usr/bin/env python3
"""Deterministic workflow gate for Specra-Ship: plan, scope, and pre-ship checks."""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

REQUIRED_SECTIONS = (
    "Objective",
    "Target Files",
    "Tasks",
    "Verification",
    "Acceptance Criteria",
)

PLACEHOLDER_PATTERNS = (
    ("TODO", re.compile(r"\bTODO\b", re.IGNORECASE)),
    ("TBD", re.compile(r"\bTBD\b", re.IGNORECASE)),
    ("FIXME", re.compile(r"\bFIXME\b", re.IGNORECASE)),
    ("implement logic here", re.compile(r"implement logic here", re.IGNORECASE)),
    ("...", re.compile(r"\.\.\.")),
)

SECRET_PATTERNS = (
    ("AWS Access Key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GitHub Token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})\b")),
    ("OpenAI API Key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}\b")),
    ("Google API Key", re.compile(r"\bAIza[0-9A-Za-z\-_]{35}\b")),
    ("Private Key Header", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----")),
    ("Bearer Token", re.compile(r"\bBearer\s+[A-Za-z0-9\-._~+/]{20,}=*")),
)

ALLOW_SECRET_RE = re.compile(r"(?:#|//).*audit:\s*allow-secret\b")

ALWAYS_DEBUG_PATTERNS = (
    ("debugger", re.compile(r"\bdebugger\b")),
    ("TODO", re.compile(r"\bTODO\b")),
    ("FIXME", re.compile(r"\bFIXME\b")),
    ("XXX", re.compile(r"\bXXX\b")),
    ("HACK", re.compile(r"\bHACK\b")),
)

PROD_ONLY_DEBUG_PATTERNS = (
    ("print(", re.compile(r"\bprint\s*\(")),
    ("console.log(", re.compile(r"\bconsole\.log\s*\(")),
)


def normalize_path(path_str: str) -> str:
    """Normalize a file path to forward slashes without leading './'."""
    cleaned = path_str.strip().replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    return cleaned


def is_test_file(path_str: str) -> bool:
    """Return True if path_str looks like an automated test file."""
    norm = normalize_path(path_str)
    parts = norm.split("/")
    filename = parts[-1] if parts else ""
    if "tests" in parts[:-1] or "__tests__" in parts[:-1]:
        return True
    return bool(
        re.match(r"^(?:test_.*|.*_test|.*\.test|.*\.spec)\.[^.]+$", filename)
    )


def run_git(args: list[str]) -> subprocess.CompletedProcess[str]:
    """Run a git command and capture output without raising."""
    return subprocess.run(
        ["git", *args],
        capture_output=True,
        text=True,
        check=False,
    )


def validate_plan(plan_path: Path) -> int:
    """Validate plan existence, required sections, and absence of placeholders."""
    if not plan_path.is_file():
        print(f"ERROR: Plan file not found: {plan_path}", file=sys.stderr)
        return 1

    content = plan_path.read_text(encoding="utf-8")
    if not content.strip():
        print(f"ERROR: Plan file is empty: {plan_path}", file=sys.stderr)
        return 1

    lines = content.splitlines()
    found_sections = set()
    for line in lines:
        heading_match = re.match(r"^\s*#{1,6}\s+(.+?)\s*$", line)
        if heading_match:
            heading = heading_match.group(1).strip().lower()
            for req in REQUIRED_SECTIONS:
                if req.lower() == heading or heading.startswith(req.lower()):
                    found_sections.add(req)

    errors: list[str] = []
    for req in REQUIRED_SECTIONS:
        if req not in found_sections:
            errors.append(f"Missing required section: '{req}'")

    for idx, line in enumerate(lines, start=1):
        for label, pattern in PLACEHOLDER_PATTERNS:
            if pattern.search(line):
                errors.append(f"Line {idx}: Found placeholder '{label}'")

    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 1

    print(f"OK: Plan '{plan_path}' passed validation.")
    return 0


def extract_target_files(plan_path: Path) -> set[str]:
    """Extract normalized file paths from the Target Files section of PLAN.md."""
    lines = plan_path.read_text(encoding="utf-8").splitlines()
    in_section = False
    targets: set[str] = set()

    for line in lines:
        heading_match = re.match(r"^\s*#{1,6}\s+(.+?)\s*$", line)
        if heading_match:
            title = heading_match.group(1).strip().lower()
            if in_section:
                break
            if title == "target files" or title.startswith("target files"):
                in_section = True
            continue

        if not in_section or not line.strip():
            continue

        backticked = re.findall(r"`([^`]+)`", line)
        if backticked:
            targets.add(normalize_path(backticked[0]))
            continue

        stripped = re.sub(r"^\s*(?:[-*]|\d+\.)\s*", "", line).strip()
        if stripped:
            token = stripped.split()[0]
            targets.add(normalize_path(token))

    return targets


def get_git_changed_files() -> list[str] | None:
    """Return modified and staged files from git, or None if not a git repo."""
    check = run_git(["rev-parse", "--is-inside-work-tree"])
    if check.returncode != 0:
        return None

    files: set[str] = set()
    for cmd in (["diff", "--name-only"], ["diff", "--cached", "--name-only"]):
        res = run_git(cmd)
        if res.returncode != 0:
            return None
        for line in res.stdout.splitlines():
            if line.strip():
                files.add(normalize_path(line))
    return sorted(files)


def check_scope(
    plan_path: Path, changed_files_arg: str | None, allow_tests: bool
) -> int:
    """Compare modified/staged files against Target Files in PLAN.md."""
    if not plan_path.is_file():
        print(f"ERROR: Plan file not found: {plan_path}", file=sys.stderr)
        return 1

    targets = extract_target_files(plan_path)
    targets.add("PLAN.md")
    targets.add(normalize_path(plan_path.name))

    if changed_files_arg is not None:
        changed = [
            normalize_path(item)
            for item in changed_files_arg.split(",")
            if item.strip()
        ]
    else:
        git_files = get_git_changed_files()
        if git_files is None:
            print(
                "ERROR: Not inside a git repository. Provide --changed-files or run inside git.",
                file=sys.stderr,
            )
            return 1
        changed = git_files

    drift = [
        f
        for f in changed
        if f not in targets and not (allow_tests and is_test_file(f))
    ]

    if drift:
        print("ERROR: Scope drift detected outside approved Target Files:", file=sys.stderr)
        for f in drift:
            print(f"  - {f}", file=sys.stderr)
        return 1

    print(f"OK: Scope check passed ({len(changed)} changed file(s) within plan).")
    return 0


def get_diff_text(diff_file: Path | None) -> str | None:
    """Read unified diff from file or current git working tree + index."""
    if diff_file is not None:
        if not diff_file.is_file():
            print(f"ERROR: Diff file not found: {diff_file}", file=sys.stderr)
            return None
        return diff_file.read_text(encoding="utf-8")

    check = run_git(["rev-parse", "--is-inside-work-tree"])
    if check.returncode != 0:
        print(
            "ERROR: Not inside a git repository. Run inside a git repo or pass --diff-file.",
            file=sys.stderr,
        )
        return None

    unstaged = run_git(["diff", "--no-color"])
    staged = run_git(["diff", "--cached", "--no-color"])
    if unstaged.returncode != 0 or staged.returncode != 0:
        print("ERROR: Failed to read git diff.", file=sys.stderr)
        return None
    return unstaged.stdout + "\n" + staged.stdout


def run_pre_ship(diff_file: Path | None, strict: bool) -> int:
    """Scan added diff lines for secrets and leftover debug markers."""
    diff_text = get_diff_text(diff_file)
    if diff_text is None:
        return 1

    current_file = "<unknown>"
    secrets_found: list[str] = []
    warnings_found: list[str] = []

    for line_no, raw_line in enumerate(diff_text.splitlines(), start=1):
        if raw_line.startswith("+++ "):
            target = raw_line[4:].strip()
            if target.startswith("b/"):
                target = target[2:]
            current_file = normalize_path(target)
            continue

        if not raw_line.startswith("+") or raw_line.startswith("+++"):
            continue

        added = raw_line[1:]
        if not ALLOW_SECRET_RE.search(added):
            for label, pattern in SECRET_PATTERNS:
                if pattern.search(added):
                    secrets_found.append(
                        f"Secret pattern ({label}) in {current_file} (diff line {line_no})"
                    )

        for label, pattern in ALWAYS_DEBUG_PATTERNS:
            if pattern.search(added):
                warnings_found.append(
                    f"Debug marker ({label}) in {current_file} (diff line {line_no})"
                )

        if not is_test_file(current_file):
            for label, pattern in PROD_ONLY_DEBUG_PATTERNS:
                if pattern.search(added):
                    warnings_found.append(
                        f"Debug marker ({label}) in {current_file} (diff line {line_no})"
                    )

    for warning in warnings_found:
        print(f"WARNING: {warning}", file=sys.stderr)
    for secret in secrets_found:
        print(f"ERROR: {secret}", file=sys.stderr)

    if secrets_found or (strict and warnings_found):
        return 1

    print(
        f"OK: Pre-ship check passed ({len(secrets_found)} secret(s), {len(warnings_found)} warning(s))."
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build CLI argument parser for audit_workflow.py."""
    parser = argparse.ArgumentParser(
        description="Specra-Ship workflow audit tool (plan, scope, and pre-ship gates)."
    )
    parser.add_argument("--plan", type=Path, help="Path to PLAN.md.")
    parser.add_argument(
        "--scope-check",
        action="store_true",
        help="Verify modified/staged files match Target Files in --plan.",
    )
    parser.add_argument(
        "--changed-files",
        help="Comma-separated changed file paths (overrides git diff for testing).",
    )
    parser.add_argument(
        "--allow-tests",
        action="store_true",
        help="Allow test files during --scope-check even if unlisted in Target Files.",
    )
    parser.add_argument(
        "--pre-ship",
        action="store_true",
        help="Scan added diff lines for secrets and leftover debug markers.",
    )
    parser.add_argument(
        "--diff-file",
        type=Path,
        help="Path to unified diff file (overrides git diff for testing).",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero if any debug marker warnings are found during --pre-ship.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.scope_check:
        if not args.plan:
            parser.error("--scope-check requires --plan <path>")
        return check_scope(args.plan, args.changed_files, args.allow_tests)

    if args.pre_ship:
        return run_pre_ship(args.diff_file, args.strict)

    if args.plan:
        return validate_plan(args.plan)

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
