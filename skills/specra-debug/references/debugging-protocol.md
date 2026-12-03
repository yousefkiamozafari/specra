# Root-Cause Debugging Protocol

## Iron Law
Never edit production code until you have reproduced the failure and verified the root cause with observed evidence.

## Phase 1: Reproduce & Capture Evidence
1. Run the exact failing command or test and record the full error message, exit code, and stack trace.
2. Check if the failure is deterministic or intermittent (timing, state pollution, environment).
3. Record the last known working state (recent commits, config changes, dependency updates).

## Phase 2: Isolate & Trace Data Flow
1. Start at the failure point in the stack trace and trace inputs backward to their origin.
2. Inspect the actual values, types, and boundary conditions at each hop (logs, targeted assertions, or a minimal reproduction script).
3. Narrow the scope until a single function, state transition, or external boundary explains the symptom.

## Phase 3: Form & Verify Hypothesis Before Editing
1. State one falsifiable hypothesis: *"If X is the cause, then inspecting or testing Y will show Z."*
2. Verify the hypothesis with read-only inspection or a failing minimal test before touching implementation code.
3. If the hypothesis is disproved, return to Phase 2—do not stack speculative fixes.

## Phase 4: Minimal Fix + Regression Test
1. Write a failing regression test that reproduces the exact bug.
2. Apply the smallest targeted fix at the root cause (not a symptom-level workaround).
3. Run the regression test and the surrounding test suite to confirm the fix and zero regressions.
4. If 3 consecutive fix attempts fail, stop editing and re-evaluate the underlying architecture or assumptions.
