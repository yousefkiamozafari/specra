#!/usr/bin/env python3
"""Generate and validate a Markdown session handoff snapshot."""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

TEMPLATE_PATH = Path(__file__).resolve().parents[1] / "templates" / "handoff-template.md"
REQUIRED_SECTIONS = (
    "Current Objective",
    "Verified State",
    "Active Blockers",
    "Exact Next Action",
)
TOKEN_BUDGET_WARN = 1500
PLACEHOLDER_PATTERNS = (
    ("TODO", re.compile(r"\bTODO\b", re.IGNORECASE)),
    ("TBD", re.compile(r"\bTBD\b", re.IGNORECASE)),
    ("fill in", re.compile(r"fill in", re.IGNORECASE)),
    ("<placeholder>", re.compile(r"<[A-Za-z0-9_.\s-]{2,}>")),
)


def run_git(args: list[str]) -> subprocess.CompletedProcess[str]:
    """Run a git command and capture output without raising."""
    return subprocess.run(["git", *args], capture_output=True, text=True, check=False)


def format_categorized_status(porcelain_output: str) -> str:
    """Group git status --porcelain lines into Staged, Unstaged, and Untracked."""
    staged: list[str] = []
    unstaged: list[str] = []
    untracked: list[str] = []

    for line in porcelain_output.splitlines():
        if len(line) < 4:
            continue
        x, y = line[0], line[1]
        path = line[3:].strip()
        if x == "?" and y == "?":
            untracked.append(f"  ?? {path}")
            continue
        if x != " ":
            staged.append(f"  {x} {path}")
        if y != " ":
            unstaged.append(f"  {y} {path}")

    if not staged and not unstaged and not untracked:
        return "(clean working tree)"

    sections: list[str] = []
    for label, items in (("Staged:", staged), ("Unstaged:", unstaged), ("Untracked:", untracked)):
        sections.append(label)
        sections.extend(items if items else ["  (none)"])
    return "\n".join(sections)


def extract_plan_progress(plan_path: Path | None) -> str:
    """Summarize checkbox completion and next task from PLAN.md or .specra/PLAN.md."""
    if plan_path is not None:
        target = plan_path
    elif Path("PLAN.md").is_file():
        target = Path("PLAN.md")
    else:
        target = Path(".specra") / "PLAN.md"
    if not target.is_file():
        return "No PLAN.md found in workspace."

    completed = 0
    pending: list[str] = []
    for line in target.read_text(encoding="utf-8").splitlines():
        done_match = re.match(r"^\s*[-*]\s+\[[xX]\]\s+(.+)$", line)
        if done_match:
            completed += 1
            continue
        todo_match = re.match(r"^\s*[-*]\s+\[\s\]\s+(.+)$", line)
        if todo_match:
            pending.append(todo_match.group(1).strip())

    total = completed + len(pending)
    if total == 0:
        return f"Found `{target}` (no task checkboxes)."

    next_task = pending[0] if pending else "All tasks complete."
    return f"Completed {completed} / {total} tasks\nNext task: {next_task}"


def collect_git_snapshot() -> dict[str, str]:
    """Collect branch, recent commits, categorized status, and diff stat."""
    if run_git(["rev-parse", "--is-inside-work-tree"]).returncode != 0:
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

    status_res = run_git(["status", "--porcelain", "-uall"])
    git_status = (
        format_categorized_status(status_res.stdout)
        if status_res.returncode == 0
        else "(unable to read git status)"
    )

    return {
        "branch": query(["rev-parse", "--abbrev-ref", "HEAD"], "(detached or unborn HEAD)"),
        "recent_commits": query(["log", "-n", "5", "--oneline"], "(no commits yet)"),
        "git_status": git_status,
        "diff_stat": query(["diff", "--stat"], "(no unstaged diff)"),
    }


def render_handoff(plan_path: Path | None) -> str:
    """Render the handoff Markdown using templates/handoff-template.md."""
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    snapshot = collect_git_snapshot()
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    plan_progress = extract_plan_progress(plan_path)
    return template.format(timestamp=timestamp, plan_progress=plan_progress, **snapshot)


def validate_handoff(handoff_path: Path) -> int:
    """Validate HANDOFF.md completeness, absence of placeholders, and token budget."""
    if not handoff_path.is_file():
        print(f"ERROR: Handoff file not found: {handoff_path}", file=sys.stderr)
        return 1

    content = handoff_path.read_text(encoding="utf-8")
    if not content.strip():
        print(f"ERROR: Handoff file is empty: {handoff_path}", file=sys.stderr)
        return 1

    lines = content.splitlines()
    section_bodies: dict[str, list[str]] = {}
    current_section: str | None = None

    for line in lines:
        heading_match = re.match(r"^\s*#{1,6}\s+(.+?)\s*$", line)
        if heading_match:
            title = heading_match.group(1).strip()
            current_section = next((req for req in REQUIRED_SECTIONS if title.lower() == req.lower()), None)
            if current_section is not None:
                section_bodies.setdefault(current_section, [])
            continue
        if current_section is not None:
            section_bodies[current_section].append(line)

    errors: list[str] = []
    for req in REQUIRED_SECTIONS:
        if req not in section_bodies:
            errors.append(f"Missing required section: '{req}'")
            continue
        body_text = re.sub(r"<!--.*?-->", "", "\n".join(section_bodies[req]), flags=re.DOTALL).strip()
        if not body_text:
            errors.append(f"Section '{req}' is empty.")

    for idx, line in enumerate(lines, start=1):
        for label, pattern in PLACEHOLDER_PATTERNS:
            if pattern.search(line):
                errors.append(f"Line {idx}: Found placeholder '{label}'")

    est_tokens = max(1, len(content.split()) * 4 // 3)
    if est_tokens > TOKEN_BUDGET_WARN:
        print(
            f"WARNING: Estimated token count ({est_tokens}) exceeds {TOKEN_BUDGET_WARN} token budget.",
            file=sys.stderr,
        )

    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 1

    print(f"OK: Handoff '{handoff_path}' passed validation (~{est_tokens} tokens).")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build CLI argument parser for generate_handoff.py."""
    parser = argparse.ArgumentParser(description="Generate or validate a Specra-Handoff snapshot.")
    parser.add_argument("--output", type=Path, default=Path("HANDOFF.md"), help="Output Markdown file path.")
    parser.add_argument("--plan", type=Path, help="Optional path to PLAN.md for task progress extraction.")
    parser.add_argument("--dry-run", action="store_true", help="Print rendered handoff to stdout without writing.")
    parser.add_argument("--validate", type=Path, help="Validate completeness and token budget of a HANDOFF.md file.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.validate is not None:
        return validate_handoff(args.validate)

    rendered = render_handoff(args.plan)
    if args.dry_run:
        print(rendered)
        return 0

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(rendered, encoding="utf-8")
    print(f"OK: Wrote handoff snapshot to '{args.output}'.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
