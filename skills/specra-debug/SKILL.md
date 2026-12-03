---
name: specra-debug
description: Use when encountering bugs, failing tests, stack traces, non-zero exits, or unexpected runtime behavior; do not use for greenfield feature design or pure conceptual Q&A.
---

# Specra-Debug

Diagnose and fix the root cause using observed evidence. Blind trial-and-error edits are strictly forbidden.

## Trigger vs. Non-Trigger

| Activate `specra-debug` | Stay Silent (Do NOT Activate) |
| --- | --- |
| Failing unit/integration tests or CI jobs | Greenfield feature implementation |
| Unhandled exceptions, stack traces, or crashes | Pure conceptual Q&A or architecture explanations |
| Unexpected runtime behavior or regressions | Read-only code review with no observed failure |
| Flaky timing, encoding, or path-resolution bugs | Formatting or documentation-only edits |

## Skill-Relative Reference Path

Resolve `<skill_dir>` as the directory containing this `SKILL.md` file (e.g., `$SkillDir\references\debugging-protocol.md` in PowerShell or `"$SKILL_DIR/references/debugging-protocol.md"` in bash/zsh). Read [references/debugging-protocol.md](references/debugging-protocol.md) for the full protocol.

## The 4-Phase Root-Cause Loop

1. **Reproduce & Capture Evidence:** Run the exact failing command or test. Record the full error message, exit code, and stack trace.
2. **Isolate & Trace Data Flow:** Trace invalid values or broken state backward from the crash site to the originating boundary.
3. **Form & Verify Hypothesis Before Editing:** State a single falsifiable hypothesis and confirm it with read-only inspection or a failing test *before* editing production code.
4. **Minimal Fix + Regression Test:** Write a failing regression test, apply the smallest root-cause fix, and execute the test suite to confirm the fix.

## Mandatory Stop-Condition

- **2-Attempt Stop Rule:** If **2 consecutive fix attempts fail**, stop editing immediately. Revert speculative edits, return to Phase 2, and re-verify your root-cause hypothesis with fresh evidence before touching code again.

## Debugging Evidence Checklist

Before claiming a bug is fixed, report all four items from direct observation:
- [ ] **Reproduction command & original failure output** (exit code / stack trace).
- [ ] **Verified root cause** (exact file, line, and broken assumption).
- [ ] **Regression test added or updated** (verified failing before fix, passing after).
- [ ] **Post-fix test run output** (exact command and pass count after the final edit).

## Anti-Rationalization Rules

| Excuse | Required Behavior |
| --- | --- |
| "I'll tweak this line and see if tests pass." | Never guess-and-check. Form and verify a hypothesis first. |
| "The bug is obvious, no regression test needed." | Every bugfix requires a regression test proving the failure is pinned. |
| "One more quick edit should fix it." | After 2 failed attempts, stop editing and re-isolate the root cause. |
| "It passed earlier, so it's still fixed." | Re-run the full relevant test suite after your final edit. |
