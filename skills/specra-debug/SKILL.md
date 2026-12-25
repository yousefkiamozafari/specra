---
name: specra-debug
description: Use when encountering bugs, failing tests, stack traces, non-zero exits, or unexpected runtime behavior requiring root-cause diagnosis; do not use for greenfield feature design, pure conceptual Q&A, or trivial one-line typo fixes.
---

# Specra-Debug

Diagnose and fix the root cause using observed evidence and a deterministic circuit-breaker log. Blind trial-and-error edits are strictly forbidden.

## Trigger vs. Non-Trigger

| Activate `specra-debug` | Stay Silent (Do NOT Activate) |
| --- | --- |
| Failing unit/integration tests or CI jobs | Greenfield feature implementation |
| Unhandled exceptions, stack traces, or crashes | Pure conceptual Q&A or architecture explanations |
| Unexpected runtime behavior or regressions | Read-only code review with no observed failure |
| Flaky timing, encoding, or path-resolution bugs | Formatting or documentation-only edits |

## Skill-Relative Path Resolution

Resolve `<skill_dir>` as the directory containing this `SKILL.md` file (e.g., `$SkillDir\scripts\debug_session.py` in PowerShell or `"$SKILL_DIR/scripts/debug_session.py"` in bash/zsh). Read [references/debugging-protocol.md](references/debugging-protocol.md) for the full protocol.

## The 4-Phase Root-Cause Loop

1. **Reproduce & Capture Evidence:** Initialize `.specra/debug/<slug>.md` with a reproduction command and a non-destructive git checkpoint:
   ```bash
   python <skill_dir>/scripts/debug_session.py --init --bug <bug-slug> --repro-cmd "<cmd>" --checkpoint
   ```
   (`--timeout` defaults to `60`s; `--bug` defaults to `active-bug`).
2. **Isolate & Trace Data Flow:** Trace invalid values or broken state backward from the crash site to the originating boundary.
3. **Form & Verify Hypothesis Before Editing:** State a single falsifiable hypothesis and confirm it with read-only inspection or a failing test *before* editing production code.
4. **Minimal Fix + Regression Test & Proof-of-Fix:** Apply the minimal root-cause fix, record the attempt (`--log-attempt` or `--record-failure`), and run `--verify-close` (which re-executes `--repro-cmd` and archives on exit `0`, or blocks closure on non-zero):
   ```bash
   python <skill_dir>/scripts/debug_session.py --log-attempt --bug <bug-slug> --hypothesis "..." --result pass|fail --evidence "..."
   python <skill_dir>/scripts/debug_session.py --verify-close --bug <bug-slug>
   ```

## Mandatory Stop-Condition & Safe Rollback

- **2-Attempt Circuit-Breaker (Exit Code `2`):** If `debug_session.py` exits `2` (`CIRCUIT BREAKER TRIGGERED`), **stop editing immediately**.
- **Anti-Loop Thrashing (`[ANTI-LOOP WARNING]`):** If consecutive failures modify the exact same file(s), halt patching and write a new root-cause hypothesis.
- **Safe Git Rollback:** Inspect or restore tracked files modified since the checkpoint without touching untracked files or `.specra/`:
  ```bash
  python <skill_dir>/scripts/debug_session.py --rollback --bug <bug-slug> --dry-run
  python <skill_dir>/scripts/debug_session.py --rollback --bug <bug-slug>
  ```
- **If `--verify-close` exits non-zero:** Complete missing evidence (`Symptom & Reproduction Command`, `Confirmed Root Cause`, `Regression Test`) or ensure `--repro-cmd` exits `0`.
- **Machine-Readable Output (`--json`) & Self-Healing:** Pass `--json` to any command for structured JSON (`skill`, `status`, `exit_code`, `circuit_breaker_tripped`, `next_action`). Non-zero exits also print `Next Action:` remediation steps.

## Anti-Rationalization Rules

| Excuse | Required Behavior |
| --- | --- |
| "I'll tweak this line and see if tests pass." | Never guess-and-check. Form and verify a hypothesis first. |
| "The bug is obvious, no regression test needed." | Every bugfix requires a regression test proving the failure is pinned. |
| "One more quick edit should fix it." | Exit code `2` from `debug_session.py` is a hard stop—re-isolate first. |
| "It passed earlier, so it's still fixed." | Run `--verify-close` only after observing a fresh post-fix `pass`. |
