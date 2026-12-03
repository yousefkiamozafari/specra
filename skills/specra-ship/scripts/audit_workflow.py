#!/usr/bin/env python3
"""Deterministic workflow gate for Specra-Ship: plan, scope, and pre-ship checks."""

from __future__ import annotations

import argparse
import fnmatch
import json
import math
import re
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass, field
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

CREDENTIAL_ASSIGN_RE = re.compile(
    r"""(?i)\b[a-z0-9_]*(?:api_key|secret|token|password|private_key|auth)[a-z0-9_]*\s*[:=]\s*['"]([^'"]{20,})['"]"""
)
MIN_ENTROPY_LEN = 20
MIN_ENTROPY_THRESHOLD = 3.8

ALLOWED_ENV_NAMES = {".env.example", ".env.sample", ".env.template"}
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


@dataclass
class CheckResult:
    """Structured outcome for a single audit check."""

    name: str
    ok: bool
    summary: str
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def normalize_path(path_str: str) -> str:
    """Normalize a file path to forward slashes without leading './'."""
    cleaned = path_str.strip().strip('"').replace("\\", "/")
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
    return bool(re.match(r"^(?:test_.*|.*_test|.*\.test|.*\.spec)\.[^.]+$", filename))


def is_blocked_env_file(path_str: str) -> bool:
    """Return True if path_str is a .env file other than safe template files."""
    name = normalize_path(path_str).split("/")[-1]
    if name == ".env":
        return True
    return name.startswith(".env.") and name not in ALLOWED_ENV_NAMES


def shannon_entropy(value: str) -> float:
    """Compute Shannon entropy in bits per character."""
    if not value:
        return 0.0
    counts = Counter(value)
    length = len(value)
    return -sum((c / length) * math.log2(c / length) for c in counts.values())


def matches_target(changed_file: str, target_pattern: str) -> bool:
    """Match changed_file against an exact path, directory prefix, or glob."""
    if target_pattern.endswith("/"):
        return changed_file.startswith(target_pattern)
    if any(ch in target_pattern for ch in "*?["):
        return fnmatch.fnmatch(changed_file, target_pattern)
    return changed_file == target_pattern


def run_git(args: list[str]) -> subprocess.CompletedProcess[str]:
    """Run a git command and capture output without raising."""
    return subprocess.run(["git", *args], capture_output=True, text=True, check=False)


def evaluate_plan(plan_path: Path) -> CheckResult:
    """Validate plan existence, required sections, and absence of placeholders."""
    if not plan_path.is_file():
        return CheckResult("plan", False, "", errors=[f"Plan file not found: {plan_path}"])

    content = plan_path.read_text(encoding="utf-8")
    if not content.strip():
        return CheckResult("plan", False, "", errors=[f"Plan file is empty: {plan_path}"])

    lines = content.splitlines()
    found_sections: set[str] = set()
    for line in lines:
        heading_match = re.match(r"^\s*#{1,6}\s+(.+?)\s*$", line)
        if heading_match:
            heading = heading_match.group(1).strip().lower()
            for req in REQUIRED_SECTIONS:
                if req.lower() == heading or heading.startswith(req.lower()):
                    found_sections.add(req)

    errors = [f"Missing required section: '{req}'" for req in REQUIRED_SECTIONS if req not in found_sections]
    for idx, line in enumerate(lines, start=1):
        for label, pattern in PLACEHOLDER_PATTERNS:
            if pattern.search(line):
                errors.append(f"Line {idx}: Found placeholder '{label}'")

    if errors:
        return CheckResult("plan", False, "", errors=errors)
    return CheckResult("plan", True, f"OK: Plan '{plan_path}' passed validation.")


def extract_target_files(plan_path: Path) -> set[str]:
    """Extract normalized file paths, globs, or directory prefixes from Target Files."""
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
            targets.add(normalize_path(stripped.split()[0]))

    return targets


def get_git_changed_files() -> list[str] | None:
    """Return modified, staged, and untracked files from git, or None if outside git."""
    if run_git(["rev-parse", "--is-inside-work-tree"]).returncode != 0:
        return None

    files: set[str] = set()
    for cmd in (["diff", "--name-only"], ["diff", "--cached", "--name-only"]):
        res = run_git(cmd)
        if res.returncode != 0:
            return None
        for line in res.stdout.splitlines():
            if line.strip():
                files.add(normalize_path(line))

    status_res = run_git(["status", "--porcelain", "-uall"])
    if status_res.returncode != 0:
        return None
    for line in status_res.stdout.splitlines():
        if len(line) < 4:
            continue
        raw_path = line[3:].strip()
        if " -> " in raw_path:
            raw_path = raw_path.split(" -> ", 1)[1]
        if raw_path:
            files.add(normalize_path(raw_path))

    return sorted(files)


def evaluate_scope(
    plan_path: Path, changed_files_arg: str | None, allow_tests: bool
) -> CheckResult:
    """Compare modified, staged, and untracked files against Target Files in PLAN.md."""
    if not plan_path.is_file():
        return CheckResult("scope_check", False, "", errors=[f"Plan file not found: {plan_path}"])

    targets = extract_target_files(plan_path)
    targets.add("PLAN.md")
    targets.add(normalize_path(plan_path.name))

    if changed_files_arg is not None:
        changed = [normalize_path(item) for item in changed_files_arg.split(",") if item.strip()]
    else:
        git_files = get_git_changed_files()
        if git_files is None:
            return CheckResult(
                "scope_check",
                False,
                "",
                errors=["Not inside a git repository. Provide --changed-files or run inside git."],
            )
        changed = git_files

    drift = [
        f
        for f in changed
        if not any(matches_target(f, pat) for pat in targets)
        and not (allow_tests and is_test_file(f))
    ]

    if drift:
        errors = ["Scope drift detected outside approved Target Files:"] + [f"  - {f}" for f in drift]
        return CheckResult("scope_check", False, "", errors=errors)

    return CheckResult("scope_check", True, f"OK: Scope check passed ({len(changed)} changed file(s) within plan).")


def get_diff_text(diff_file: Path | None) -> tuple[str | None, str | None]:
    """Read unified diff from file or current git working tree + index."""
    if diff_file is not None:
        if not diff_file.is_file():
            return None, f"Diff file not found: {diff_file}"
        return diff_file.read_text(encoding="utf-8"), None

    if run_git(["rev-parse", "--is-inside-work-tree"]).returncode != 0:
        return None, "Not inside a git repository. Run inside a git repo or pass --diff-file."

    unstaged = run_git(["diff", "--no-color"])
    staged = run_git(["diff", "--cached", "--no-color"])
    if unstaged.returncode != 0 or staged.returncode != 0:
        return None, "Failed to read git diff."
    return unstaged.stdout + "\n" + staged.stdout, None


def evaluate_pre_ship(diff_file: Path | None, strict: bool) -> CheckResult:
    """Scan added diff lines and changed files for secrets, .env files, and debug markers."""
    diff_text, err = get_diff_text(diff_file)
    if diff_text is None:
        return CheckResult("pre_ship", False, "", errors=[err or "Unable to read diff."])

    current_file = "<unknown>"
    secrets_found: list[str] = []
    warnings_found: list[str] = []
    flagged_env_files: set[str] = set()

    if diff_file is None:
        for changed in get_git_changed_files() or []:
            if is_blocked_env_file(changed) and changed not in flagged_env_files:
                flagged_env_files.add(changed)
                secrets_found.append(f"Blocked .env file in working tree: {changed}")

    for line_no, raw_line in enumerate(diff_text.splitlines(), start=1):
        if raw_line.startswith("+++ "):
            target = raw_line[4:].strip()
            if target.startswith("b/"):
                target = target[2:]
            current_file = normalize_path(target)
            if is_blocked_env_file(current_file) and current_file not in flagged_env_files:
                flagged_env_files.add(current_file)
                secrets_found.append(f"Blocked .env file in diff: {current_file}")
            continue

        if not raw_line.startswith("+") or raw_line.startswith("+++"):
            continue

        added = raw_line[1:]
        if not ALLOW_SECRET_RE.search(added):
            matched_regex = False
            for label, pattern in SECRET_PATTERNS:
                if pattern.search(added):
                    secrets_found.append(f"Secret pattern ({label}) in {current_file} (diff line {line_no})")
                    matched_regex = True

            if not matched_regex:
                for assign_match in CREDENTIAL_ASSIGN_RE.finditer(added):
                    secret_val = assign_match.group(1)
                    if len(secret_val) >= MIN_ENTROPY_LEN and shannon_entropy(secret_val) >= MIN_ENTROPY_THRESHOLD:
                        secrets_found.append(
                            f"High-entropy credential assignment in {current_file} (diff line {line_no})"
                        )

        for label, pattern in ALWAYS_DEBUG_PATTERNS:
            if pattern.search(added):
                warnings_found.append(f"Debug marker ({label}) in {current_file} (diff line {line_no})")

        if not is_test_file(current_file):
            for label, pattern in PROD_ONLY_DEBUG_PATTERNS:
                if pattern.search(added):
                    warnings_found.append(f"Debug marker ({label}) in {current_file} (diff line {line_no})")

    ok = not secrets_found and not (strict and warnings_found)
    summary = (
        f"OK: Pre-ship check passed ({len(secrets_found)} secret(s), {len(warnings_found)} warning(s))."
        if ok
        else ""
    )
    return CheckResult("pre_ship", ok, summary, errors=secrets_found, warnings=warnings_found)


def emit_results(results: list[CheckResult], output_format: str) -> int:
    """Emit text or JSON output and return 0 if all checks passed, else 1."""
    overall_ok = all(r.ok for r in results)

    if output_format == "json":
        payload = {
            "status": "pass" if overall_ok else "fail",
            "checks": {
                r.name: {"ok": r.ok, "errors": r.errors, "warnings": r.warnings}
                for r in results
            },
            "errors": [err for r in results for err in r.errors],
            "warnings": [warn for r in results for warn in r.warnings],
        }
        print(json.dumps(payload, indent=2))
        return 0 if overall_ok else 1

    for r in results:
        for warn in r.warnings:
            print(f"WARNING: {warn}", file=sys.stderr)
        for err in r.errors:
            prefix = "" if err.startswith("  -") else "ERROR: "
            print(f"{prefix}{err}", file=sys.stderr)
        if r.ok and r.summary:
            print(r.summary)

    return 0 if overall_ok else 1


def build_parser() -> argparse.ArgumentParser:
    """Build CLI argument parser for audit_workflow.py."""
    parser = argparse.ArgumentParser(
        description="Specra-Ship workflow audit tool (plan, scope, and pre-ship gates)."
    )
    parser.add_argument("--plan", type=Path, help="Path to PLAN.md.")
    parser.add_argument("--scope-check", action="store_true", help="Verify changed files match Target Files in --plan.")
    parser.add_argument("--changed-files", help="Comma-separated changed file paths (overrides git diff for testing).")
    parser.add_argument("--allow-tests", action="store_true", help="Allow test files during --scope-check.")
    parser.add_argument("--pre-ship", action="store_true", help="Scan added diff lines for secrets and debug markers.")
    parser.add_argument("--diff-file", type=Path, help="Path to unified diff file (overrides git diff for testing).")
    parser.add_argument("--strict", action="store_true", help="Fail on any debug marker warnings during --pre-ship.")
    parser.add_argument("--all", action="store_true", help="Run --plan, --scope-check, and --pre-ship together.")
    parser.add_argument("--format", choices=("text", "json"), default="text", help="Output format (default: text).")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.all:
        if not args.plan:
            parser.error("--all requires --plan <path>")
        results = [
            evaluate_plan(args.plan),
            evaluate_scope(args.plan, args.changed_files, args.allow_tests),
            evaluate_pre_ship(args.diff_file, args.strict),
        ]
        return emit_results(results, args.format)

    if args.scope_check:
        if not args.plan:
            parser.error("--scope-check requires --plan <path>")
        return emit_results([evaluate_scope(args.plan, args.changed_files, args.allow_tests)], args.format)

    if args.pre_ship:
        return emit_results([evaluate_pre_ship(args.diff_file, args.strict)], args.format)

    if args.plan:
        return emit_results([evaluate_plan(args.plan)], args.format)

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
