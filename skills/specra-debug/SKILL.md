---
name: specra-debug
description: Use when encountering bugs, failing tests, stack traces, or unexpected runtime behavior; do not use for new feature design or pure Q&A.
---

# Specra-Debug

Find and fix the root cause with observed evidence. Blind trial-and-error edits are strictly forbidden.

## When to Use

- **Use:** Failing tests, runtime exceptions, stack traces, regressions, or unexpected behavior.
- **Skip:** New feature implementation or conceptual Q&A.

## The 4-Phase Loop

Follow [references/debugging-protocol.md](references/debugging-protocol.md) in strict order:

1. **Reproduce & Capture Evidence:** Run the failing command, capture the exact error and stack trace, and confirm reproducibility.
2. **Isolate & Trace Data Flow:** Trace invalid values or broken state backward from the crash site to the source.
3. **Form & Verify Hypothesis Before Editing:** State a single falsifiable hypothesis and confirm it with evidence before modifying code.
4. **Minimal Fix + Regression Test:** Write a failing test for the bug, apply the minimal root-cause fix, and run the test suite to verify.

## Hard Rules

- **No blind edits:** Never guess-and-check across multiple files hoping a test turns green.
- **One hypothesis at a time:** Test and confirm before changing implementation.
- **3-strike stop:** If 3 fix attempts fail, pause and re-examine the architecture or assumptions.
