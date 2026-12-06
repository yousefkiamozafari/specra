---
name: specra-handoff
description: Use when a session grows long, context approaches capacity, or work pauses mid-task and must resume cleanly; do not use for short single-turn Q&A or completed tasks with no pending state.
---

# Specra-Handoff

Capture a deterministic, verifiable `HANDOFF.md` snapshot so the next session or teammate resumes immediately without re-discovering context or guessing state.

## Trigger vs. Non-Trigger

| Activate `specra-handoff` | Stay Silent (Do NOT Activate) |
| --- | --- |
| Long multi-turn session nearing context limits | Short, single-turn Q&A or quick lookups |
| Pausing mid-plan or mid-implementation | Task is 100% finished with clean git state |
| Switching branches, machines, or handing off to another agent | Read-only codebase exploration with no pending work |
| Blocked on external credentials, CI, or user decision | Routine status reply mid-step |

## Skill-Relative Path Resolution

Resolve `<skill_dir>` as the directory containing this `SKILL.md` file. **Never** assume `./scripts/` exists in the user's project root.

- **macOS / Linux (`bash` / `zsh`):**
  ```bash
  SKILL_DIR="/path/to/skills/specra-handoff"
  python3 "$SKILL_DIR/scripts/generate_handoff.py" --output HANDOFF.md
  ```
- **Windows (`PowerShell`):**
  ```powershell
  $SkillDir = "C:\path\to\skills\specra-handoff"
  python "$SkillDir\scripts\generate_handoff.py" --output HANDOFF.md
  ```

## The 2-Step Handoff Workflow

### Step 1: Generate the Deterministic Snapshot
Run the snapshot generator (use `--dry-run` first if you want to preview stdout before writing):

```bash
python <skill_dir>/scripts/generate_handoff.py --output HANDOFF.md
```

The script renders [templates/handoff-template.md](templates/handoff-template.md) with live `git` branch, last 5 commits, categorized `git status`, `git diff --stat`, and `PLAN.md` (or `.specra/PLAN.md`) task progress. Outside a git repository, it falls back cleanly to `"Not a git repository"`.

- **If exit code is `1`:** Inspect stderr for invalid `--output` path or permission errors, resolve the path issue, and re-run until exit code `0`.

### Step 2: Complete Decision Fields & Validate
Open `HANDOFF.md` and replace the placeholder comments in these four sections:

1. **`Current Objective`:** 1–2 sentences stating the exact task goal and scope.
2. **`Verified State`:** Only file paths, test counts, and command outputs directly observed in this session. Clearly separate **verified facts** from **unverified assumptions** or untested edits.
3. **`Active Blockers`:** Exact failing command, missing secret/permission, or open design decision (or `None` if unblocked).
4. **`Exact Next Action`:** The single concrete command or file edit to execute first when resuming.

Validate completeness and token budget (`<= 1500` estimated tokens) before finishing:

```bash
python <skill_dir>/scripts/generate_handoff.py --validate HANDOFF.md
```

- **If `--validate` exits `1`:** Fill in any missing sections or remove placeholder text (`TODO`, `TBD`, `fill in`, `<...>`) and re-run `--validate` until exit code `0`.

## Anti-Rationalization Rules

| Excuse | Required Behavior |
| --- | --- |
| "I can summarize the git state from memory." | Always run `generate_handoff.py`; never guess branch names, commits, or diff stats. |
| "Tests should pass on the next run." | Never write "tests pass" unless observed after the final edit; mark untested work as unverified. |
| "I'll just leave a short chat message instead." | Write `HANDOFF.md` (or `--dry-run` output if read-only) so state persists across sessions. |
