#!/usr/bin/env python3
"""Deterministic Proof-of-Fix, Safe-Rollback & Circuit-Breaker engine for Specra-Debug."""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_SLUG = "active-bug"
CONSECUTIVE_FAIL_LIMIT = 2
DEFAULT_TIMEOUT = 60

CLOSE_REQUIRED_SECTIONS = (
    "Symptom & Reproduction Command",
    "Confirmed Root Cause",
    "Regression Test",
)

PLACEHOLDER_RE = re.compile(r"\b(?:TBD|TODO)\b", re.IGNORECASE)
ATTEMPT_RESULT_RE = re.compile(r"\*\*Result:\*\*\s*`(fail|pass)`", re.IGNORECASE)
ATTEMPT_FILES_RE = re.compile(r"\*\*Files:\*\*\s*`([^`]*)`")


def sanitize_slug(raw: str | None) -> str:
    """Sanitize a bug name into a lowercase URL-safe slug."""
    if not raw or not raw.strip():
        return DEFAULT_SLUG
    slug = re.sub(r"[^a-z0-9]+", "-", raw.strip().lower()).strip("-")
    return slug or DEFAULT_SLUG


def get_git_root() -> Path | None:
    """Return the Git repository root directory, or None outside a git repo."""
    res = run_git(["rev-parse", "--show-toplevel"])
    if res.returncode != 0 or not res.stdout.strip():
        return None
    return Path(res.stdout.strip())


def resolve_session_file(state_file: Path | None, slug: str) -> Path:
    """Return explicit --file/--state-file or <repo_root>/.specra/debug/<slug>.md."""
    if state_file is not None:
        return state_file
    base = get_git_root() or Path(".")
    return base / ".specra" / "debug" / f"{slug}.md"


def run_git(args: list[str]) -> subprocess.CompletedProcess[str]:
    """Run a git command with unquoted UTF-8 paths and safe decoding."""
    return subprocess.run(
        ["git", "-c", "core.quotepath=false", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def get_modified_tracked_files() -> list[str]:
    """Return sorted list of modified/staged tracked files excluding .specra/."""
    if run_git(["rev-parse", "--is-inside-work-tree"]).returncode != 0:
        return []
    files: set[str] = set()
    for cmd in (["diff", "--name-only"], ["diff", "--cached", "--name-only"]):
        res = run_git(cmd)
        if res.returncode == 0:
            for line in res.stdout.splitlines():
                norm = line.strip().replace("\\", "/")
                if norm and not (norm == ".specra" or norm.startswith(".specra/")):
                    files.add(norm)
    return sorted(files)


def run_repro_command(cmd: str, timeout: int) -> tuple[int, str]:
    """Execute a shell reproduction command and return (exit_code, truncated_snippet)."""
    try:
        res = subprocess.run(
            cmd,
            shell=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
        combined = (res.stdout + "\n" + res.stderr).strip()
        snippet = combined[:400] + ("..." if len(combined) > 400 else "")
        return res.returncode, snippet or "(no output)"
    except subprocess.TimeoutExpired:
        return 124, f"Timed out after {timeout}s"


def capture_checkpoint_metadata() -> tuple[dict[str, str] | None, str | None]:
    """Capture non-destructive git HEAD and dangling stash snapshot."""
    if run_git(["rev-parse", "--is-inside-work-tree"]).returncode != 0:
        return None, "Not inside a git repository."
    head_res = run_git(["rev-parse", "HEAD"])
    if head_res.returncode != 0:
        return None, "Repository has no commits yet (unborn HEAD)."
    head_sha = head_res.stdout.strip()
    stash_res = run_git(["stash", "create"])
    snapshot = stash_res.stdout.strip() if stash_res.returncode == 0 and stash_res.stdout.strip() else "none"
    dirty = get_modified_tracked_files()
    return {
        "Checkpoint HEAD": head_sha,
        "Checkpoint Snapshot": snapshot,
        "Checkpoint Dirty Files": ", ".join(dirty) if dirty else "none",
    }, None


def read_metadata(text: str) -> dict[str, str]:
    """Read key: value metadata lines from the top of the debug session file."""
    meta: dict[str, str] = {}
    for line in text.splitlines():
        if line.startswith("## "):
            break
        m = re.match(r"^([A-Za-z ]+):\s*(.+)$", line)
        if m:
            meta[m.group(1).strip()] = m.group(2).strip()
    return meta


def upsert_metadata(session_file: Path, updates: dict[str, str]) -> None:
    """Insert or update metadata lines right below the top title."""
    lines = session_file.read_text(encoding="utf-8", errors="replace").splitlines()
    existing = read_metadata("\n".join(lines))
    existing.update(updates)

    body_start = 0
    for idx, line in enumerate(lines):
        if line.startswith("## "):
            body_start = idx
            break

    title_line = lines[0] if lines else "# Debug Session"
    meta_lines = [f"{k}: {v}" for k, v in existing.items()]
    new_lines = [title_line, ""] + meta_lines + [""] + lines[body_start:]
    session_file.write_text("\n".join(new_lines).rstrip() + "\n", encoding="utf-8")


def init_session(
    slug: str,
    session_file: Path,
    repro_cmd: str | None,
    timeout: int,
    checkpoint: bool,
) -> int:
    """Create a structured debugging evidence log, optionally running repro_cmd and checkpoint."""
    session_file.parent.mkdir(parents=True, exist_ok=True)
    meta_lines: list[str] = []
    if repro_cmd:
        meta_lines.append(f"Repro Command: {repro_cmd}")

    if checkpoint:
        cp_meta, cp_err = capture_checkpoint_metadata()
        if cp_meta is None:
            print(f"ERROR: Cannot create checkpoint: {cp_err}", file=sys.stderr)
            return 1
        for k, v in cp_meta.items():
            meta_lines.append(f"{k}: {v}")

    baseline_text = "TBD"
    repro_rc = 0
    if repro_cmd:
        repro_rc, snippet = run_repro_command(repro_cmd, timeout)
        baseline_text = f"Exit Code: {repro_rc}\n```text\n{snippet}\n```"

    meta_block = ("\n".join(meta_lines) + "\n\n") if meta_lines else ""
    symptom_text = f"`{repro_cmd}`" if repro_cmd else "TBD"
    content = (
        f"# Debug Session: {slug}\n\n"
        f"{meta_block}"
        f"## Bug Slug\n{slug}\n\n"
        f"## Symptom & Reproduction Command\n{symptom_text}\n\n"
        f"## Baseline Failure Evidence\n{baseline_text}\n\n"
        "## Attempt Log\n_No attempts logged yet._\n\n"
        "## Confirmed Root Cause\nTBD\n\n"
        "## Regression Test\nTBD\n"
    )
    session_file.write_text(content, encoding="utf-8")
    print(f"OK: Initialized debug session '{slug}' at '{session_file}'.")
    return 1 if (repro_cmd and repro_rc != 0) else 0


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
    """Append a numbered attempt, check anti-loop thrashing, and enforce 2-fail circuit breaker."""
    if not session_file.is_file():
        print(f"ERROR: Debug session file not found: {session_file}", file=sys.stderr)
        return 1

    text = session_file.read_text(encoding="utf-8", errors="replace")
    sections = parse_sections(text)
    if "Attempt Log" not in sections:
        print(f"ERROR: Missing '## Attempt Log' section in {session_file}", file=sys.stderr)
        return 1

    existing_entries: list[tuple[str, str]] = []
    for line in sections["Attempt Log"]:
        res_m = ATTEMPT_RESULT_RE.search(line)
        if res_m:
            files_m = ATTEMPT_FILES_RE.search(line)
            existing_entries.append((res_m.group(1).lower(), files_m.group(1).strip() if files_m else ""))

    modified_files = get_modified_tracked_files()
    files_str = ", ".join(modified_files) if modified_files else "none"
    attempt_num = len(existing_entries) + 1
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    entry = (
        f"- **Attempt {attempt_num}** [{timestamp}] | **Result:** `{result}` "
        f"| **Hypothesis:** {hypothesis} | **Evidence:** {evidence} | **Files:** `{files_str}`"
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

    if result.lower() == "fail" and existing_entries:
        prev_res, prev_files = existing_entries[-1]
        if prev_res == "fail" and prev_files and prev_files != "none" and prev_files == files_str:
            print(
                f"[ANTI-LOOP WARNING] Consecutive failures modified the exact same file(s): {files_str}.\n"
                "You are thrashing on the same code. Halt patching and write a new root-cause hypothesis.",
                file=sys.stderr,
            )

    all_results = [r for r, _ in existing_entries] + [result.lower()]
    consecutive_fails = 0
    for r in reversed(all_results):
        if r == "fail":
            consecutive_fails += 1
        else:
            break

    if consecutive_fails >= CONSECUTIVE_FAIL_LIMIT:
        mod_display = ", ".join(modified_files) if modified_files else "none"
        print(
            f"CIRCUIT BREAKER TRIGGERED: {consecutive_fails} consecutive failed fix attempts recorded.\n"
            f"Modified tracked files: {mod_display}\n"
            "STOP editing code immediately. Run '--rollback --dry-run' to inspect or restore tracked files\n"
            "to the saved checkpoint, then re-verify a fresh root-cause hypothesis.",
            file=sys.stderr,
        )
        return 2

    print(f"OK: Logged Attempt {attempt_num} ({result}) to '{session_file}'.")
    return 0


def rollback_session(session_file: Path, dry_run: bool) -> int:
    """Safely inspect or restore tracked files changed since the saved checkpoint."""
    if run_git(["rev-parse", "--is-inside-work-tree"]).returncode != 0:
        print("ERROR: Not inside a git repository. Rollback requires git.", file=sys.stderr)
        return 1

    if not session_file.is_file():
        print(f"ERROR: Debug session file not found: {session_file}", file=sys.stderr)
        return 1

    meta = read_metadata(session_file.read_text(encoding="utf-8", errors="replace"))
    head_sha = meta.get("Checkpoint HEAD")
    snapshot = meta.get("Checkpoint Snapshot", "none")
    if not head_sha:
        print(f"ERROR: No checkpoint recorded in '{session_file}'. Run with --checkpoint first.", file=sys.stderr)
        return 1

    target_ref = snapshot if snapshot and snapshot != "none" else head_sha
    diff_res = run_git(["diff", "--name-only", target_ref])
    if diff_res.returncode != 0:
        print(f"ERROR: Failed to diff against checkpoint '{target_ref}'.", file=sys.stderr)
        return 1

    files_to_restore = [
        f.strip()
        for f in diff_res.stdout.splitlines()
        if f.strip() and not (f.strip() == ".specra" or f.strip().startswith(".specra/"))
    ]

    if dry_run:
        stat_res = run_git(["diff", "--stat", target_ref])
        print("DRY-RUN: Tracked files that would be restored to checkpoint:")
        for f in files_to_restore:
            print(f"  - {f}")
        if stat_res.stdout.strip():
            print(stat_res.stdout.rstrip())
        return 0

    if not files_to_restore:
        print("OK: Working tree matches checkpoint; nothing to restore.")
        return 0

    repo_root = get_git_root() or Path(".")
    restore_res = subprocess.run(
        ["git", "-c", "core.quotepath=false", "checkout", target_ref, "--", *files_to_restore],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if restore_res.returncode != 0:
        print(f"ERROR: Rollback failed: {restore_res.stderr}", file=sys.stderr)
        return 1

    print(f"OK: Restored {len(files_to_restore)} tracked file(s) to checkpoint '{target_ref[:8]}'.")
    return 0


def verify_close(
    session_file: Path,
    slug: str,
    purge: bool = False,
    repro_cmd_override: str | None = None,
    timeout: int = DEFAULT_TIMEOUT,
) -> int:
    """Verify required evidence, re-run repro_cmd if present, and archive/purge."""
    if not session_file.is_file():
        print(f"ERROR: Debug session file not found: {session_file}", file=sys.stderr)
        return 1

    text = session_file.read_text(encoding="utf-8", errors="replace")
    meta = read_metadata(text)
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

    repro_cmd = repro_cmd_override or meta.get("Repro Command")
    if repro_cmd:
        rc, snippet = run_repro_command(repro_cmd, timeout)
        if rc != 0:
            print(
                f"ERROR: Proof-of-fix failed (repro_cmd exited {rc}); closure blocked.",
                file=sys.stderr,
            )
            fail_rc = log_attempt(
                session_file,
                "verify-close proof-of-fix check",
                "fail",
                f"repro_cmd exited {rc}: {snippet}",
            )
            return fail_rc if fail_rc != 0 else 1

    if purge:
        session_file.unlink()
        print(f"OK: Debug session '{session_file}' verified and purged.")
        return 0

    ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    base = get_git_root() or Path(".")
    archive_dir = base / ".specra" / "debug" / "archive"
    archive_dir.mkdir(parents=True, exist_ok=True)
    archive_path = archive_dir / f"{ts}-{slug}.md"
    shutil.move(str(session_file), str(archive_path))
    print(f"OK: Debug session verified and archived to '{archive_path}'.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build CLI argument parser for debug_session.py."""
    parser = argparse.ArgumentParser(
        description="Specra-Debug Proof-of-Fix, Safe-Rollback & Circuit-Breaker engine."
    )
    parser.add_argument("--init", nargs="?", const=DEFAULT_SLUG, metavar="SLUG", help="Initialize a debug session log.")
    parser.add_argument("--bug", metavar="SLUG", help="Bug slug (default: active-bug).")
    parser.add_argument("--file", "--state-file", dest="state_file", type=Path, help="Explicit debug session file path.")
    parser.add_argument("--repro-cmd", help="Shell command reproducing the bug (re-executed on --verify-close).")
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT, help="Timeout in seconds for --repro-cmd (default: 60).")
    parser.add_argument("--checkpoint", action="store_true", help="Record a non-destructive git checkpoint.")
    parser.add_argument("--rollback", action="store_true", help="Restore tracked files modified since checkpoint.")
    parser.add_argument("--dry-run", action="store_true", help="Preview --rollback without modifying files.")
    parser.add_argument("--log-attempt", action="store_true", help="Log a fix attempt.")
    parser.add_argument("--record-failure", action="store_true", help="Record a failed fix attempt (shorthand for --log-attempt --result fail).")
    parser.add_argument("--hypothesis", help="Hypothesis tested in this attempt.")
    parser.add_argument("--result", choices=("fail", "pass"), help="Outcome of this attempt.")
    parser.add_argument("--evidence", help="Observed command/test output for this attempt.")
    parser.add_argument("--verify-close", action="store_true", help="Verify evidence and proof-of-fix before closing.")
    parser.add_argument("--purge", action="store_true", help="Delete the active debug log instead of archiving on --verify-close.")
    parser.add_argument("--json", action="store_true", dest="json_output", help="Emit structured JSON output to stdout.")
    return parser


def derive_debug_next_action(rc: int, slug: str, anti_loop: bool, repro_cmd: str | None) -> str:
    """Return a deterministic Next Action hint for Specra-Debug."""
    if rc == 2:
        return (
            f"Run '--rollback --bug {slug} --dry-run' to inspect/restore edits, "
            "then form a new root-cause hypothesis."
        )
    if anti_loop:
        return "Halt patching the same file(s); re-isolate data flow and test a new hypothesis."
    if rc != 0:
        if repro_cmd:
            return f"Fix the failing repro command ('{repro_cmd}') or complete missing sections, then re-run --verify-close."
        return "Complete missing evidence sections and ensure a passing attempt before --verify-close."
    return "Continue debugging or run --verify-close when fixed."


def count_consecutive_fails(session_file: Path) -> int:
    """Count trailing consecutive failed attempts in session_file."""
    if not session_file.is_file():
        return 0
    sections = parse_sections(session_file.read_text(encoding="utf-8", errors="replace"))
    results = [
        m.group(1).lower()
        for line in sections.get("Attempt Log", [])
        for m in [ATTEMPT_RESULT_RE.search(line)]
        if m
    ]
    consec = 0
    for r in reversed(results):
        if r == "fail":
            consec += 1
        else:
            break
    return consec


def dispatch_debug_action(
    parser: argparse.ArgumentParser, args: argparse.Namespace, slug: str, session_file: Path
) -> int:
    """Execute the requested debug_session subcommand and return its exit code."""
    if args.init is not None:
        return init_session(slug, session_file, args.repro_cmd, args.timeout, args.checkpoint)
    if args.rollback:
        return rollback_session(session_file, args.dry_run)
    if args.checkpoint:
        if not session_file.is_file():
            print(f"ERROR: Debug session file not found: {session_file}", file=sys.stderr)
            return 1
        cp_meta, cp_err = capture_checkpoint_metadata()
        if cp_meta is None:
            print(f"ERROR: Cannot create checkpoint: {cp_err}", file=sys.stderr)
            return 1
        upsert_metadata(session_file, cp_meta)
        print(f"OK: Saved git checkpoint to '{session_file}'.")
        return 0
    if args.record_failure:
        if not (args.hypothesis and args.evidence):
            parser.error("--record-failure requires --hypothesis and --evidence")
        return log_attempt(session_file, args.hypothesis, "fail", args.evidence)
    if args.log_attempt:
        if not (args.hypothesis and args.result and args.evidence):
            parser.error("--log-attempt requires --hypothesis, --result, and --evidence")
        return log_attempt(session_file, args.hypothesis, args.result, args.evidence)
    if args.verify_close:
        return verify_close(session_file, slug, args.purge, args.repro_cmd, args.timeout)
    parser.print_help()
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    raw_slug = args.bug if args.bug else (args.init if args.init else DEFAULT_SLUG)
    slug = sanitize_slug(raw_slug)
    session_file = resolve_session_file(args.state_file, slug)

    if not args.json_output:
        rc = dispatch_debug_action(parser, args, slug, session_file)
        if rc != 0:
            meta = read_metadata(session_file.read_text(encoding="utf-8", errors="replace")) if session_file.is_file() else {}
            hint = derive_debug_next_action(rc, slug, False, meta.get("Repro Command"))
            print(f"Next Action: {hint}", file=sys.stderr)
        return rc

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        rc = dispatch_debug_action(parser, args, slug, session_file)

    captured = buf.getvalue()
    meta = read_metadata(session_file.read_text(encoding="utf-8", errors="replace")) if session_file.is_file() else {}
    consec_fails = count_consecutive_fails(session_file)
    anti_loop = "[ANTI-LOOP WARNING]" in captured
    repro_cmd = args.repro_cmd or meta.get("Repro Command")
    status = "blocked" if rc == 2 else ("pass" if rc == 0 else "fail")
    payload = {
        "skill": "specra-debug",
        "status": status,
        "exit_code": rc,
        "bug": slug,
        "state_file": str(session_file),
        "consecutive_failures": consec_fails,
        "circuit_breaker_tripped": rc == 2 or consec_fails >= CONSECUTIVE_FAIL_LIMIT,
        "anti_loop_warning": anti_loop,
        "repro_cmd": repro_cmd,
        "checkpoint": meta.get("Checkpoint HEAD"),
        "next_action": derive_debug_next_action(rc, slug, anti_loop, repro_cmd),
        "messages": [ln for ln in captured.splitlines() if ln.strip()],
    }
    print(json.dumps(payload, indent=2))
    return rc


if __name__ == "__main__":
    sys.exit(main())
