#!/usr/bin/env python3
"""Cross-Skill State Synchronizer & Token-Efficient Session Resumer for Specra-Handoff."""

from __future__ import annotations

import argparse
import json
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
DEFAULT_MAX_TOKENS = 1500
NOISE_LOCKFILES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "Cargo.lock",
    "go.sum",
    "uv.lock",
}
PLACEHOLDER_PATTERNS = (
    ("TODO", re.compile(r"\bTODO\b", re.IGNORECASE)),
    ("TBD", re.compile(r"\bTBD\b", re.IGNORECASE)),
    ("fill in", re.compile(r"fill in", re.IGNORECASE)),
    ("<placeholder>", re.compile(r"<[A-Za-z0-9_.\s-]{2,}>")),
)
ATTEMPT_RESULT_RE = re.compile(r"\*\*Result:\*\*\s*`(fail|pass)`", re.IGNORECASE)
ATTEMPT_HYP_RE = re.compile(r"\*\*Hypothesis:\*\*\s*([^|]+)")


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


def get_git_root() -> Path | None:
    """Return the Git repository root directory, or None outside a git repo."""
    res = run_git(["rev-parse", "--show-toplevel"])
    if res.returncode != 0 or not res.stdout.strip():
        return None
    return Path(res.stdout.strip())


def estimate_tokens(text: str) -> int:
    """Estimate token count deterministically (~4 chars per token)."""
    return max(1, round(len(text) / 4))


def is_noise_file(path_str: str) -> bool:
    """Return True for lockfiles or .specra/** internal artifacts."""
    norm = path_str.strip().strip('"').replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    if norm == ".specra" or norm.startswith(".specra/"):
        return True
    return norm.split("/")[-1] in NOISE_LOCKFILES


def format_categorized_status(
    porcelain_output: str, include_noise: bool = False
) -> tuple[str, list[str], list[str]]:
    """Group git status into Staged, Unstaged, Untracked, filtering lockfiles/.specra/**."""
    staged: list[str] = []
    unstaged: list[str] = []
    untracked: list[str] = []
    primary_files: list[str] = []
    omitted_noise: list[str] = []

    for line in porcelain_output.splitlines():
        if len(line) < 4:
            continue
        x, y = line[0], line[1]
        raw_path = line[3:].strip()
        if " -> " in raw_path:
            raw_path = raw_path.split(" -> ", 1)[1].strip()
        if len(raw_path) >= 2 and raw_path[0] == '"' and raw_path[-1] == '"':
            raw_path = raw_path[1:-1]
        path = raw_path
        if not include_noise and is_noise_file(path):
            if path not in omitted_noise:
                omitted_noise.append(path)
            continue

        if path not in primary_files:
            primary_files.append(path)
        if x == "?" and y == "?":
            untracked.append(f"  ?? {path}")
            continue
        if x != " ":
            staged.append(f"  {x} {path}")
        if y != " ":
            unstaged.append(f"  {y} {path}")

    if not staged and not unstaged and not untracked and not omitted_noise:
        return "(clean working tree)", [], []

    sections: list[str] = []
    for label, items in (("Staged:", staged), ("Unstaged:", unstaged), ("Untracked:", untracked)):
        sections.append(label)
        sections.extend(items if items else ["  (none)"])
    if omitted_noise:
        preview = ", ".join(omitted_noise[:5])
        if len(omitted_noise) > 5:
            preview += f", +{len(omitted_noise) - 5} more"
        sections.append(f"Omitted {len(omitted_noise)} noisy/lockfile(s): {preview}")
    return "\n".join(sections), primary_files, omitted_noise


def extract_plan_progress(plan_path: Path | None) -> tuple[str, str]:
    """Return (formatted_progress, next_task) from PLAN.md or .specra/PLAN.md."""
    if plan_path is not None:
        target = plan_path
    elif Path("PLAN.md").is_file():
        target = Path("PLAN.md")
    elif (Path(".specra") / "PLAN.md").is_file():
        target = Path(".specra") / "PLAN.md"
    else:
        root = get_git_root()
        if root is not None and (root / "PLAN.md").is_file():
            target = root / "PLAN.md"
        elif root is not None:
            target = root / ".specra" / "PLAN.md"
        else:
            target = Path(".specra") / "PLAN.md"

    if not target.is_file():
        return "No PLAN.md found in workspace.", "None"

    completed = 0
    pending: list[str] = []
    for line in target.read_text(encoding="utf-8", errors="replace").splitlines():
        if re.match(r"^\s*[-*]\s+\[[xX]\]\s+(.+)$", line):
            completed += 1
            continue
        todo_match = re.match(r"^\s*[-*]\s+\[\s\]\s+(.+)$", line)
        if todo_match:
            pending.append(todo_match.group(1).strip())

    total = completed + len(pending)
    if total == 0:
        return f"Found `{target}` (no task checkboxes).", "None"

    next_task = pending[0] if pending else "All tasks complete."
    return f"Completed {completed} / {total} tasks\nNext task: {next_task}", next_task


def extract_active_debug_sessions() -> tuple[str, list[dict[str, str]]]:
    """Scan .specra/debug/*.md (ignoring archive/) and summarize active debug logs."""
    base = get_git_root() or Path(".")
    debug_dir = base / ".specra" / "debug"
    if not debug_dir.is_dir():
        return "None", []

    summaries: list[str] = []
    parsed: list[dict[str, str]] = []
    for md in sorted(debug_dir.glob("*.md")):
        text = md.read_text(encoding="utf-8", errors="replace")
        slug = md.stem
        repro = ""
        checkpoint = ""
        for line in text.splitlines():
            if line.startswith("Repro Command:"):
                repro = line.split(":", 1)[1].strip()
            elif line.startswith("Checkpoint HEAD:"):
                checkpoint = line.split(":", 1)[1].strip()[:12]

        results: list[tuple[str, str]] = []
        for line in text.splitlines():
            rm = ATTEMPT_RESULT_RE.search(line)
            if rm:
                hm = ATTEMPT_HYP_RE.search(line)
                results.append((rm.group(1).lower(), hm.group(1).strip() if hm else ""))

        consec_fails = 0
        for r, _ in reversed(results):
            if r == "fail":
                consec_fails += 1
            else:
                break

        status = f"CIRCUIT BREAKER ({consec_fails} fails)" if consec_fails >= 2 else f"{consec_fails} consecutive fail(s)"
        latest_hyp = results[-1][1] if results else "none"
        parts = [f"- **{slug}** [{status}]", f"latest hypothesis: `{latest_hyp}`"]
        if repro:
            parts.append(f"repro: `{repro}`")
        if checkpoint:
            parts.append(f"checkpoint: `{checkpoint}`")
        summaries.append(" | ".join(parts))
        parsed.append({"slug": slug, "repro": repro, "status": status})

    return ("\n".join(summaries), parsed) if summaries else ("None", [])


def extract_config_summary() -> str:
    """Summarize .specra/config.json guardrails if present."""
    base = get_git_root() or Path(".")
    cfg_path = base / ".specra" / "config.json"
    if not cfg_path.is_file():
        return "No .specra/config.json found."
    try:
        cfg = json.loads(cfg_path.read_text(encoding="utf-8", errors="replace"))
        if not isinstance(cfg, dict):
            return "Malformed .specra/config.json (expected JSON object)."
    except json.JSONDecodeError:
        return "Malformed .specra/config.json."

    v_cmd = cfg.get("verify_cmd", "") or "(none)"
    max_del = cfg.get("max_deleted_lines", 300)
    prot_count = len(cfg.get("protected_paths", []))
    return f"verify_cmd=`{v_cmd}` | max_deleted_lines={max_del} | {prot_count} protected path(s)"


def collect_git_snapshot(include_noise: bool = False, compact: bool = False) -> dict[str, object]:
    """Collect branch, recent commits, categorized status, and diff stat."""
    if run_git(["rev-parse", "--is-inside-work-tree"]).returncode != 0:
        fallback = "Not a git repository"
        return {
            "branch": fallback,
            "recent_commits": fallback,
            "git_status": fallback,
            "diff_stat": fallback,
            "primary_files": [],
        }

    def query(args: list[str], empty_msg: str) -> str:
        res = run_git(args)
        if res.returncode != 0:
            return empty_msg
        output = res.stdout.rstrip()
        return output if output else empty_msg

    status_res = run_git(["status", "--porcelain", "-uall"])
    if status_res.returncode == 0:
        git_status, primary_files, omitted_noise = format_categorized_status(status_res.stdout, include_noise)
    else:
        git_status, primary_files, omitted_noise = "(unable to read git status)", [], []

    commit_limit = "3" if compact else "5"
    diff_stat = query(["diff", "--stat"], "(no unstaged diff)")
    if compact:
        diff_lines = diff_stat.splitlines()
        if len(diff_lines) > 10:
            diff_stat = "\n".join(diff_lines[:10] + [f"... ({len(diff_lines) - 10} more lines trimmed)"])

    return {
        "branch": query(["rev-parse", "--abbrev-ref", "HEAD"], "(detached or unborn HEAD)"),
        "recent_commits": query(["log", "-n", commit_limit, "--oneline"], "(no commits yet)"),
        "git_status": git_status,
        "diff_stat": diff_stat,
        "primary_files": primary_files,
        "omitted_noise_count": len(omitted_noise),
    }


def build_resume_prompt(
    branch: str,
    next_task: str,
    debug_items: list[dict[str, str]],
    primary_files: list[str],
) -> str:
    """Build a compact copy-ready resume prompt for the next agent session."""
    lines = [
        f"Branch: {branch}",
        f"Next Plan Task: {next_task}",
    ]
    if debug_items:
        dbg_str = "; ".join(
            f"{d['slug']} ({d['status']})" + (f" --repro-cmd \"{d['repro']}\"" if d["repro"] else "")
            for d in debug_items
        )
        lines.append(f"Active Debug: {dbg_str}")
    files_str = ", ".join(primary_files[:8]) if primary_files else "none"
    if len(primary_files) > 8:
        files_str += f" (+{len(primary_files) - 8} more)"
    lines.append(f"Modified Files: {files_str}")
    return "\n".join(lines)


def render_handoff(
    plan_path: Path | None, include_noise: bool = False, compact: bool = False
) -> tuple[str, int, dict[str, object]]:
    """Render the handoff Markdown and return (rendered_text, estimated_tokens, meta)."""
    template = TEMPLATE_PATH.read_text(encoding="utf-8", errors="replace")
    snapshot = collect_git_snapshot(include_noise=include_noise, compact=compact)
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    plan_progress, next_task = extract_plan_progress(plan_path)
    active_debug, debug_items = extract_active_debug_sessions()
    config_summary = extract_config_summary()
    resume_prompt = build_resume_prompt(
        str(snapshot["branch"]),
        next_task,
        debug_items,
        list(snapshot["primary_files"]),  # type: ignore[arg-type]
    )

    draft = template.format(
        timestamp=timestamp,
        est_tokens="0",
        resume_prompt=resume_prompt,
        plan_progress=plan_progress,
        active_debug=active_debug,
        config_summary=config_summary,
        branch=snapshot["branch"],
        recent_commits=snapshot["recent_commits"],
        git_status=snapshot["git_status"],
        diff_stat=snapshot["diff_stat"],
    )
    tokens = estimate_tokens(draft)
    final_text = draft.replace("**Estimated Tokens:** ~0 tokens", f"**Estimated Tokens:** ~{tokens} tokens", 1)
    meta = {
        "active_debug_count": len(debug_items),
        "omitted_noise_count": int(snapshot.get("omitted_noise_count", 0)),
        "resume_prompt": resume_prompt,
    }
    return final_text, estimate_tokens(final_text), meta


def validate_handoff(handoff_path: Path, json_output: bool = False, max_tokens: int = DEFAULT_MAX_TOKENS) -> int:
    """Validate HANDOFF.md completeness, absence of placeholders, and token budget."""
    if not handoff_path.is_file():
        if json_output:
            print(json.dumps({
                "skill": "specra-handoff", "status": "fail", "exit_code": 1,
                "output_file": str(handoff_path), "estimated_tokens": 0,
                "max_tokens": max_tokens, "token_budget_exceeded": False,
                "active_debug_count": 0, "omitted_noise_count": 0,
                "next_action": f"Run generate_handoff.py --output {handoff_path} to create it.",
                "resume_prompt": "",
            }, indent=2))
        else:
            print(f"ERROR: Handoff file not found: {handoff_path}", file=sys.stderr)
            print(f"Next Action: Run generate_handoff.py --output {handoff_path} to create it.", file=sys.stderr)
        return 1

    content = handoff_path.read_text(encoding="utf-8", errors="replace")
    if not content.strip():
        if json_output:
            print(json.dumps({
                "skill": "specra-handoff", "status": "fail", "exit_code": 1,
                "output_file": str(handoff_path), "estimated_tokens": 0,
                "max_tokens": max_tokens, "token_budget_exceeded": False,
                "active_debug_count": 0, "omitted_noise_count": 0,
                "next_action": f"Re-generate {handoff_path} and fill in decision sections.",
                "resume_prompt": "",
            }, indent=2))
        else:
            print(f"ERROR: Handoff file is empty: {handoff_path}", file=sys.stderr)
            print(f"Next Action: Re-generate {handoff_path} and fill in decision sections.", file=sys.stderr)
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
    over_budget = est_tokens > max_tokens

    if json_output:
        status = "fail" if errors else ("warn" if over_budget else "pass")
        next_action = (
            "Fill in missing sections or remove TODO/TBD placeholders and re-run --validate."
            if errors
            else ("Re-run with --compact to trim size." if over_budget else "Handoff validated; ready to resume.")
        )
        print(json.dumps({
            "skill": "specra-handoff",
            "status": status,
            "exit_code": 1 if errors else 0,
            "output_file": str(handoff_path),
            "estimated_tokens": est_tokens,
            "max_tokens": max_tokens,
            "token_budget_exceeded": over_budget,
            "active_debug_count": 0,
            "omitted_noise_count": 0,
            "next_action": next_action,
            "resume_prompt": "",
        }, indent=2))
        return 1 if errors else 0

    if over_budget:
        print(
            f"WARNING: Estimated token count ({est_tokens}) exceeds {max_tokens} token budget.",
            file=sys.stderr,
        )
        print("Next Action: Re-run generate_handoff.py with --compact to reduce token count.", file=sys.stderr)

    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        print("Next Action: Fill in missing sections or remove TODO/TBD placeholders and re-run --validate.", file=sys.stderr)
        return 1

    print(f"OK: Handoff '{handoff_path}' passed validation (~{est_tokens} tokens).")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build CLI argument parser for generate_handoff.py."""
    parser = argparse.ArgumentParser(description="Generate or validate a Specra-Handoff snapshot.")
    parser.add_argument("--output", type=Path, default=Path("HANDOFF.md"), help="Output Markdown file path.")
    parser.add_argument("--plan", type=Path, help="Optional path to PLAN.md (defaults to PLAN.md or .specra/PLAN.md).")
    parser.add_argument("--dry-run", action="store_true", help="Print rendered handoff to stdout without writing.")
    parser.add_argument("--validate", type=Path, help="Validate completeness and token budget of a HANDOFF.md file.")
    parser.add_argument("--max-tokens", type=int, default=DEFAULT_MAX_TOKENS, help="Token budget warning threshold (default: 1500).")
    parser.add_argument("--compact", action="store_true", help="Trim verbose diff/commit listings for smaller token footprint.")
    parser.add_argument("--include-noise", action="store_true", help="Include lockfiles and .specra/** in primary working tree status.")
    parser.add_argument("--json", action="store_true", dest="json_output", help="Emit structured JSON output to stdout.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.validate is not None:
        return validate_handoff(args.validate, json_output=args.json_output, max_tokens=args.max_tokens)

    rendered, est_tokens, meta = render_handoff(
        args.plan, include_noise=args.include_noise, compact=args.compact
    )
    over_budget = est_tokens > args.max_tokens

    if not args.dry_run:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")

    if args.json_output:
        next_action = (
            f"Re-run with --compact to trim output below {args.max_tokens} tokens."
            if over_budget
            else f"Fill decision sections and run --validate {args.output}."
        )
        print(json.dumps({
            "skill": "specra-handoff",
            "status": "warn" if over_budget else "pass",
            "exit_code": 0,
            "output_file": None if args.dry_run else str(args.output),
            "estimated_tokens": est_tokens,
            "max_tokens": args.max_tokens,
            "token_budget_exceeded": over_budget,
            "active_debug_count": meta["active_debug_count"],
            "omitted_noise_count": meta["omitted_noise_count"],
            "next_action": next_action,
            "resume_prompt": meta["resume_prompt"],
        }, indent=2))
        return 0

    if over_budget:
        print(
            f"[WARN] Token budget exceeded (~{est_tokens} > {args.max_tokens} tokens). Consider --compact.",
            file=sys.stderr,
        )
        print("Next Action: Re-run with --compact to trim verbose diff/commit output.", file=sys.stderr)

    if args.dry_run:
        print(rendered)
        return 0

    print(f"OK: Wrote handoff snapshot to '{args.output}' (~{est_tokens} tokens).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
