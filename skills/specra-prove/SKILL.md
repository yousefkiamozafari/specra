---
name: specra-prove
description: Use when claiming code changes are done, verified, or tests pass, or when auditing a diff for deleted/weakened tests, silent error swallowing, blanket suppressions, unwired code, or stale zero-test proof; do not use for planning or secret scanning (use specra-ship), root-cause debugging (use specra-debug), session handoffs (use specra-handoff), or read-only Q&A.
version: 1.0.0
compatibility: Offline only (zero network access); Python 3.11+ standard library only; git CLI required.
---

# Specra-Prove

Enforce quality honesty and live, working-tree-bound verification proof before any agent claims "done" or "tests pass."

## Trigger vs. Non-Trigger

| Activate `specra-prove` | Use Another Skill / Stay Silent |
| --- | --- |
| Running tests to prove changes pass | Planning, scope checks, or secret scanning (`specra-ship`) |
| Before saying "done", "fixed", or "all tests pass" | Diagnosing failing stack traces (`specra-debug`) |
| Auditing diffs for test tampering or swallowed errors | Capturing session continuity (`specra-handoff`) |
| Checking newly added modules/symbols are wired in | Read-only explanations or conceptual Q&A |

## Skill-Relative Path Resolution

Resolve `<skill_dir>` as the directory containing this `SKILL.md` file. Always use forward slashes in examples and **never** assume `./scripts/` exists in the project root.

- **macOS / Linux (`bash` / `zsh`):**
  ```bash
  SKILL_DIR="/path/to/skills/specra-prove"
  python3 "$SKILL_DIR/scripts/prove.py" run -- python3 -m unittest
  python3 "$SKILL_DIR/scripts/prove.py" audit
  ```
- **Windows (`PowerShell`):**
  ```powershell
  $SkillDir = "C:/path/to/skills/specra-prove"
  python "$SkillDir/scripts/prove.py" run -- python -m unittest
  python "$SkillDir/scripts/prove.py" audit
  ```

See [README.md](README.md) for full CLI flags, `.specra/prove.json` schema, and JSON envelopes.

## Mandatory 4-Step Workflow

1. **Run Live Verification via `prove.py run`:** Execute the real test command inside `run` so a receipt is bound to the exact pre/post working-tree fingerprint inside `<git_dir>/specra-prove/latest.json`. Never paste recalled or stale output as proof.
   ```bash
   python <skill_dir>/scripts/prove.py run --label default -- <cmd> [args...]
   ```
   - Default mode uses `shell=False`. Only pass `--shell-cmd "<cmd>"` for trusted commands needing `&&` or pipelines.
   - Multi-stack repositories can store independent receipts via `--label backend` / `--label frontend`.
2. **Audit Before Claiming Done:** Run `prove.py audit` (add `--json` for structured output, `--base <ref>` for branch diffs, `--strict` to fail on `WARN`, or `--strict-wiring` to block on `unwired_code`).
   ```bash
   python <skill_dir>/scripts/prove.py audit --json
   ```
3. **Fix Root Causes for Every `BLOCK` Finding:** Never weaken assertions, skip tests, swallow errors, silence linters blindly, or insert placeholder `specra:prove-allow` comments to force a green run. After any edit, re-run `prove.py run` and then `prove.py audit`.
4. **Report Every `WARN` and Waived Finding:** Explicitly disclose every remaining `WARN` finding and every entry in `waived_findings` (including reason and source) in your final response.

## Rule Families & Severities

| Rule Family | `BLOCK` | `WARN` |
| --- | --- | --- |
| `test_tampering` | Deleted test file/function, added skip/xfail/ignore/only, assertion drop, tautologies, swallowed test errors | Weakened strict-to-loose assertions, commented-out assertions |
| `error_swallowing` | Python bare/`Exception`/`BaseException: pass`; JS/TS empty `catch {}` or `.catch(() => {})` | Silent constant return/continue, narrow typed `pass`, `.catch(() => null)`, Go empty `if err != nil {}` / `_ = err` |
| `suppression_added` | Blanket pragmas (`# type: ignore`, `# noqa`, `pylint: disable=all`, `@ts-nocheck`, `@ts-ignore`, `/* eslint-disable */`, bare `// nolint`, `# pragma: no cover`) | Targeted pragmas (`# type: ignore[code]`, `# noqa: E501`, `@ts-expect-error`, `eslint-disable-next-line`, `nolint:linter`, `#[allow(...)]`, `@SuppressWarnings`, `# nosec`) |
| `unwired_code` | Escalated under `--strict-wiring` | New non-entrypoint production file or top-level Python symbol with zero non-test references |
| `proof_freshness` | Missing, failed, timed-out, tree-mutated, zero-test, stale, expired, or corrupt receipt | Zero-test run explicitly permitted via `--allow-zero-tests` |
| `waiver_audit` | Empty, `< 10` non-whitespace char, or placeholder-only waiver reason (`INVALID_WAIVER`) | — |

## Exit Codes

- `0`: `PASS`, or `WARN` without `--strict`.
- `1`: Any `BLOCK` finding, or any `WARN` finding under `--strict`.
- `2`: Operational, CLI, malformed `.specra/prove.json`, or Git error.

## Waiver Policy

- Inline: `# specra:prove-allow: <concrete reason >= 10 chars>` (or `//` / `/* ... */`).
- CLI: `--allow <rule>:<path-or-glob>:<concrete reason >= 10 chars>` (repeatable).
- Placeholder reasons (`todo`, `temp`, `skip`, `ok`, `wip`, etc.) are rejected as `BLOCK` (`INVALID_WAIVER`). Valid waivers always remain visible in `waived_findings`.

## Honest Threat Model

- **Defends against:** Accidental agent shortcuts, lazy test tampering, silent-green zero-test runs, stale verification claims after post-test edits, blanket suppressions, and blatantly unwired new modules/symbols.
- **Does NOT claim:** Tamper-proofing against a malicious local adversary with full shell write access to `.git/`. `integrity_sha256` detects accidental corruption/inconsistency, not adversarial forgery.
- **Fingerprinting guarantee:** Never mutates `.git/index` or writes loose objects into `.git/objects/`.
- **`--no-proof` transparency:** Explicitly sets `"proof_status": "SKIPPED_BY_FLAG"` (never `"VALID"`).

## Anti-Rationalization Rules

| Excuse | Required Behavior |
| --- | --- |
| "I ran the tests two edits ago." | Run `prove.py run` again; `PROOF_STALE` catches even 1-byte edits. |
| "The suite exited 0, so tests passed." | Zero-test runs (`Ran 0 tests`, `collected 0 items`) are blocked by `PROOF_ZERO_TESTS`. |
| "I'll add `# type: ignore` or `specra:prove-allow: temp`." | Fix the root cause; blanket suppressions and placeholder waivers fail with exit `1`. |
| "I moved the test file, so I'll pass `--no-proof`." | `git diff -M` tracks renames cleanly; keep proof verification active. |
| "I can omit WARN/waived items for brevity." | Every `WARN` and `waived_findings` entry must be surfaced to the user. |
