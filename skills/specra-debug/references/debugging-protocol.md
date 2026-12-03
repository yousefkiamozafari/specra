# Root-Cause Debugging Protocol

## Iron Law
Never edit production code until you have reproduced the failure and verified the root cause with observed evidence.

## Phase 1: Reproduce & Capture Evidence
1. Run the exact failing command or test and record the full error message, exit code, and stack trace.
2. Confirm whether the failure is deterministic or intermittent (timing, shared state, OS/path differences).
3. Record the last known working state (recent commits, config changes, dependency updates).

## Phase 2: Isolate & Trace Data Flow
1. Start at the failure point in the stack trace and trace invalid inputs or broken state backward to their origin.
2. Inspect actual runtime values, types, and boundary conditions at each hop using targeted logs, assertions, or a minimal reproduction script.
3. Narrow the scope until a single function, state transition, or external boundary explains the symptom.

## Phase 3: Form & Verify Hypothesis Before Editing
1. State one falsifiable hypothesis: *"If X is the cause, then inspecting or testing Y will show Z."*
2. Verify the hypothesis with read-only inspection or a failing minimal test before touching implementation code.
3. If the hypothesis is disproved, return to Phase 2—do not stack speculative fixes.

## Phase 4: Minimal Fix + Regression Test
1. Write a failing regression test that reproduces the exact bug.
2. Apply the smallest targeted fix at the root cause (never a symptom-level workaround).
3. Run the regression test and the surrounding test suite to confirm the fix and zero regressions.

## 2-Attempt Stop-Condition
If **2 consecutive fix attempts fail** (`debug_session.py --log-attempt` exits `2` with `CIRCUIT BREAKER TRIGGERED`), **stop editing immediately**. Revert speculative changes, return to Phase 2, and re-verify your root-cause hypothesis with fresh evidence before making another edit. Before concluding, run `debug_session.py --verify-close` to confirm all evidence fields and a passing latest attempt.
