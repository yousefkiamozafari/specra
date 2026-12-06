---
name: specra-debug
description: Use when encountering bugs, failing tests, stack traces, non-zero exits, or unexpected runtime behavior; do not use for greenfield feature design or pure conceptual Q&A.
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

1. **Reproduce & Capture Evidence:** Initialize `.specra/debug/<slug>.md` (defaults to `active-bug` when `--bug` is omitted) and record the exact failing command, exit code, and stack trace:
   ```bash
   python <skill_dir>/scripts/debug_session.py --init --bug <bug-slug>
   ```
2. **Isolate & Trace Data Flow:** Trace invalid values or broken state backward from the crash site to the originating boundary.
3. **Form & Verify Hypothesis Before Editing:** State a single falsifiable hypothesis and confirm it with read-only inspection or a failing test *before* editing production code.
4. **Minimal Fix + Regression Test & Log Attempt:** Write a failing regression test, apply the minimal root-cause fix, run the test suite, and record the attempt:
   ```bash
   python <skill_dir>/scripts/debug_session.py --log-attempt --bug <bug-slug> --hypothesis "..." --result pass|fail --evidence "..."
   ```
   Fill in `Confirmed Root Cause` and `Regression Test`, then verify and auto-archive (or `--purge` to delete) before closing:
   ```bash
   python <skill_dir>/scripts/debug_session.py --verify-close --bug <bug-slug>
   ```

## Mandatory Stop-Condition (Exit Code `2`)

- **2-Attempt Circuit-Breaker:** If `debug_session.py --log-attempt` exits with code **`2`** (`CIRCUIT BREAKER TRIGGERED`), **stop editing code immediately**. Revert speculative edits, return to Phase 2, and re-verify your root-cause hypothesis with fresh evidence.
- **If `--verify-close` exits `1`:** Complete missing evidence (`Symptom & Reproduction Command`, `Confirmed Root Cause`, `Regression Test`) or ensure the latest attempt is `pass`, then re-run `--verify-close`.

## Anti-Rationalization Rules

| Excuse | Required Behavior |
| --- | --- |
| "I'll tweak this line and see if tests pass." | Never guess-and-check. Form and verify a hypothesis first. |
| "The bug is obvious, no regression test needed." | Every bugfix requires a regression test proving the failure is pinned. |
| "One more quick edit should fix it." | Exit code `2` from `debug_session.py` is a hard stop—re-isolate first. |
| "It passed earlier, so it's still fixed." | Run `--verify-close` only after observing a fresh post-fix `pass`. |
