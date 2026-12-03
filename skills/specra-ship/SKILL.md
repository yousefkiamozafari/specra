---
name: specra-ship
description: Use when implementing features, fixing bugs, or making multi-file code changes; do not use for pure Q&A, conceptual explanations, or read-only codebase exploration.
---

# Specra-Ship

Ship verified, scoped changes with zero blind edits, zero scope drift, and zero leaked secrets or debug leftovers.

> **Path Resolution:** Resolve `<skill_dir>` as the directory containing this `SKILL.md` file. Never assume `./scripts/` exists in the target project root.

## When to Use

- **Use:** Feature implementation, bug fixes, refactors, or any multi-file change.
- **Skip:** Pure Q&A, documentation lookups, or read-only exploration.

## The 4-Step Loop

### 1. Complexity Gate
- **Trivial (<20 lines, single file, zero architectural risk):** Skip `PLAN.md`, inspect the target file, make the minimal edit, and run relevant tests + `--pre-ship`.
- **Non-trivial (features, bugfixes, multi-file or interface changes):** Execute Steps 2–4 in full.

### 2. Minimal Plan
1. **Inspect target files first.** Blind edits to unread files are forbidden.
2. Draft `PLAN.md` in the project root using [templates/plan-template.md](templates/plan-template.md) with these exact sections:
   - `Objective`
   - `Target Files`
   - `Tasks`
   - `Verification`
   - `Acceptance Criteria`
3. Validate the plan before writing code:
   ```bash
   python <skill_dir>/scripts/audit_workflow.py --plan PLAN.md
   ```
   Fix any missing sections or placeholder markers (`TODO`, `TBD`, `FIXME`, `...`) until the command exits `0`.

### 3. Test-First Execution
1. Write or update automated tests covering the planned behavior and edge cases.
2. Implement the minimal code change to satisfy the tests.
3. Run the test suite and verify all targeted tests pass. Never claim tests pass without executing them after your final edit.

### 4. Scope & Pre-Ship Gate
Run both deterministic gates before concluding:

```bash
python <skill_dir>/scripts/audit_workflow.py --scope-check --plan PLAN.md
python <skill_dir>/scripts/audit_workflow.py --pre-ship
```

- **Scope drift:** Revert unintended edits or update `PLAN.md` explicitly if scope legitimately expanded. Use `--allow-tests` if new test files were added outside `Target Files`.
- **Pre-ship secrets:** Remove any flagged secret immediately. For intentional test fixtures or regex definitions, add `audit: allow-secret` in a `#` or `//` comment on that line.
- **Debug markers:** Remove `debugger`, `TODO`, `FIXME`, `XXX`, `HACK`, and production `print(` / `console.log(` calls. Pass `--strict` to fail on any debug warning.
