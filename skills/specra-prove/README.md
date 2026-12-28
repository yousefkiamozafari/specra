# Specra-Prove

Deterministic, offline, zero-dependency verification proof and quality-honesty guardrail for AI coding agents.

## What Problem It Solves

While `specra-ship` enforces plan scope and secret scanning, `specra-debug` enforces root-cause debugging, and `specra-handoff` handles session continuity, **`specra-prove`** enforces **quality honesty and live proof**:

- Prevents citing stale test output after post-test edits (`PROOF_STALE`).
- Catches silent-green zero-test runs (`Ran 0 tests`, `collected 0 items`, `[no test files]`, etc.).
- Detects deleted/skipped/weakened tests, tautological assertions, and swallowed test exceptions.
- Flags newly added silent error swallowing and blanket linter/type suppressions without punishing untouched legacy code.
- Spots blatantly unwired newly added production files and top-level Python symbols.
- Audits every waiver (`specra:prove-allow:` and `--allow`) and blocks placeholder justifications.

## Requirements & Compatibility

- **Runtime:** Python 3.11+ standard library only (zero third-party `pip` packages).
- **Network:** Completely offline — zero outbound network requests.
- **Tools:** `git` CLI installed on `PATH`.
- **Platforms:** Windows (PowerShell 5.1+, paths with spaces, Unicode filenames, CRLF/LF), macOS, and Linux.

## Quick Start

```powershell
# Windows PowerShell
$SkillDir = "C:/path/to/skills/specra-prove"
python "$SkillDir/scripts/prove.py" run -- python -m unittest
python "$SkillDir/scripts/prove.py" audit --json
```

```bash
# macOS / Linux
SKILL_DIR="/path/to/skills/specra-prove"
python3 "$SKILL_DIR/scripts/prove.py" run -- python3 -m unittest
python3 "$SKILL_DIR/scripts/prove.py" audit --json
```

## Subcommands

| Subcommand | Description |
| --- | --- |
| `run [--label NAME] [--timeout SEC] [--shell-cmd CMD] [--allow-zero-tests] [--receipt-path PATH] [--json] [-- CMD...]` | Runs verification command, records pre/post working-tree fingerprints, bounded output tails, `zero_test_warning`, and `integrity_sha256` inside `<git_dir>/specra-prove/latest.json`. |
| `audit [--base REF] [--label NAME] [--max-age-minutes N] [--ignore-docs-for-proof] [--allow-zero-tests] [--no-proof] [--strict] [--strict-wiring] [--allow RULE:GLOB:REASON] [--receipt-path PATH] [--json]` | Runs all 6 rule families against the working-tree diff (plus untracked non-ignored files) and validates proof receipt freshness. |
| `status [--label NAME] [--max-age-minutes N] [--ignore-docs-for-proof] [--receipt-path PATH] [--json]` | Read-only check comparing stored receipt(s) against the live working-tree fingerprint. |
| `init [--force] [--json]` | Creates optional `.specra/prove.json` config (refuses overwrite without `--force`). |
| `clean [--receipt-path PATH] [--json]` | Removes `<git_dir>/specra-prove/` (or specified receipt file); exits `0` even if already absent. |

### Security Note: `--shell-cmd`

By default, `run` executes commands with `shell=False` using the argument vector after `--`. Only pass `--shell-cmd "<cmd>"` for **trusted** commands that require shell syntax (`&&`, pipes, redirection). Shell runs are explicitly recorded in the receipt as `"execution_mode": "shell"`.

## Optional Configuration (`.specra/prove.json`)

`specra-prove` works zero-config out of the box. Generate an optional config via `prove.py init`:

```json
{
  "test_globs": [],
  "ignore_globs": [],
  "doc_globs": [],
  "entrypoint_globs": [],
  "labels": {}
}
```

Malformed JSON, unknown keys, or invalid value types fail deterministically with exit code `2`.

## JSON Output Envelope (`audit --json`)

```json
{
  "schema_version": "1.0",
  "tool": "specra-prove",
  "version": "1.0.0",
  "repo_root": "/path/to/repo",
  "base_ref": "HEAD",
  "fingerprint": "<sha256>",
  "excluded_docs": [],
  "overall_status": "PASS",
  "proof_status": "VALID",
  "parser_modes": ["python-ast"],
  "findings": [],
  "waived_findings": [],
  "summary": {
    "block_count": 0,
    "warn_count": 0,
    "info_count": 0,
    "waived_count": 0,
    "files_inspected": 2
  },
  "next_action": "All checks passed with fresh proof."
}
```

## Exit Codes

- `0` — `PASS`, or `WARN` without `--strict`.
- `1` — Any `BLOCK` finding, or `WARN` when `--strict` is set.
- `2` — Operational, CLI, config validation, or Git error.

## Waiver Policy

- Inline waiver (single line / adjacent line): `# specra:prove-allow: <reason>` (Python) or `// specra:prove-allow: <reason>` / `/* specra:prove-allow: <reason> */`.
- CLI waiver (repeatable): `--allow <rule>:<path-or-glob>:<reason>`.
- Reasons must be at least 10 non-whitespace characters and cannot consist solely of placeholders (`todo`, `fixme`, `tbd`, `temp`, `temporary`, `later`, `skip`, `ignore`, `because`, `ok`, `needed`, `wip`, `xxx`, `test`).
- Every valid waiver is recorded in `waived_findings` so reviewers always see what was bypassed.

## Honest Threat Model

- **What `specra-prove` defends against:** Accidental coding-agent shortcuts, deleted/skipped/weakened tests, silent-green zero-test runs, stale "tests pass" claims after edits, newly added error swallowing, blanket suppressions, and obviously unwired new files or symbols.
- **What it does NOT defend against:** A malicious local adversary with full write access to `.git/` can forge receipts, rewrite history, or bypass local scripts. `integrity_sha256` detects accidental corruption/inconsistency, not adversarial tampering.
- **Side-effect-free fingerprinting:** `compute_fingerprint()` never modifies `.git/index` and never writes loose objects into `.git/objects/`. Untracked Python bytecode caches (`__pycache__/`, `*.pyc`, `*.pyo`) are ignored so running `unittest`/`pytest` without a `.gitignore` does not trigger false `PROOF_TREE_MUTATED` failures (tracked `.pyc` files are still hashed).
- **Parser honesty:** Python `.py` files use `python-ast`; non-Python code files (`.js`, `.jsx`, `.ts`, `.tsx`, `.mjs`, `.cjs`, `.go`, `.rs`, `.java`, `.kt`, `.kts`, `.cs`, `.pyi`) use `lexical-heuristic` (comment/string stripping with regex rules). Both modes are disclosed in `parser_modes`.

## Heuristic Trade-offs

- Lexical analysis for non-Python languages does not perform full semantic type resolution; dynamic references, reflection, or string-based imports can trigger conservative `unwired_code` warnings (`WARN` by default, `BLOCK` only with `--strict-wiring`).
- Python assertion helper tracking follows direct local helper calls in the same test file up to depth 3; cross-module assertion helpers may require a justified waiver if refactoring removes local assertions.
