<p align="center">
  <img src="assets/specra-hero.svg" alt="Specra v1.9.0 — Deterministic Guardrails for AI Coding Agents (Ship, Debug, Prove, Handoff)" width="100%" />
</p>

<p align="center">
  <a href="https://github.com/yousefkiamozafari/specra/actions/workflows/ci.yml"><img src="https://github.com/yousefkiamozafari/specra/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="License: MIT" /></a>
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/Dependencies-Zero%20%C2%B7%20stdlib%20only-10B981" alt="Zero Dependencies" />
  <img src="https://img.shields.io/badge/Release-v1.9.0-3B82F6" alt="Release v1.9.0" />
</p>

<p align="center">
  <strong>Specra</strong> pairs concise, vendor-neutral <code>SKILL.md</code> workflows with zero-dependency Python guardrails that enforce real exit codes before AI coding agents ship bad changes.<br />
  Stop scope drift, leaked secrets, speculative debug loops, unverified test claims, and lost session context across <strong>Claude Code</strong>, <strong>Codex CLI</strong>, <strong>Cursor</strong>, <strong>OpenCode</strong>, and <strong>Google Antigravity</strong>.
</p>

---

## Why Specra?

Prompt-only rules rely on goodwill. Specra enforces deterministic local checks that exit `1` or `2` with an explicit `Next Action:` hint until the code actually passes.

| Raw AI Agent Behavior | What Specra Enforces Deterministically |
| --- | --- |
| Edits unrelated files outside the agreed task | `audit_workflow.py --scope-check` blocks modified, staged, **and untracked** drift against `PLAN.md` (with glob & directory support) |
| Leaves API keys, high-entropy tokens, or `.env` files in diffs | `audit_workflow.py --pre-ship` scans added lines (including `tests/`), detects Shannon entropy, blocks `.env`, and tracks `suppressed_secrets` |
| Overwrites CI workflows, `Dockerfile`, or deletes 500 lines silently | `.specra/config.json` enforces `protected_paths` and `max_deleted_lines` blast-radius limits unless explicitly bypassed |
| Claims "fixed it!" without running tests or thrashes in circles | `debug_session.py` requires `--repro-cmd` to exit `0` on `--verify-close`, trips a **2-fail circuit-breaker** (exit `2`), warns on same-file thrashing, and offers non-destructive `--rollback` |
| Deletes/skips tests, swallows errors, adds blanket suppressions, or cites stale/zero-test output | `prove.py` binds live test receipts to a side-effect-free working-tree fingerprint and audits diffs with 6 deterministic rule families (`--json`, exit `0`/`1`/`2`) |
| Loses branch, plan, and debug state when context fills up | `generate_handoff.py --compact` syncs `PLAN.md`, active debug logs, and `.specra/config.json` into a token-budgeted copy-ready `## Resume Prompt` |

---

## How It Works

<p align="center">
  <img src="assets/specra-workflow.svg" alt="Specra v1.9.0 4-pillar animated architecture: Specra-Ship scope and secret firewall, Specra-Debug circuit-breaker and proof-of-fix, Specra-Prove live receipts and quality honesty, and Specra-Handoff cross-skill context bridge" width="100%" />
</p>

<p align="center">
  <img src="assets/specra-live-demo.svg" alt="Specra v1.9.0 animated 4-scene terminal demo showing Specra-Ship, Specra-Debug, Specra-Prove, and Specra-Handoff" width="100%" />
</p>

---

## Use Specra With Your AI Agent

### 1. Install in One Command

```bash
npx skills add yousefkiamozafari/specra
```

> **Windows PowerShell:** If `ExecutionPolicy` blocks `npx.ps1`, run `cmd /c npx skills add yousefkiamozafari/specra`.

<details>
<summary><strong>Manual installation paths (all 5 supported agents)</strong></summary>

Clone or copy `skills/specra-ship`, `skills/specra-debug`, `skills/specra-prove`, and `skills/specra-handoff` into your agent's skills directory:

- **Claude Code:** `~/.claude/skills/` (or `.claude/skills/` in your project)
- **OpenAI Codex CLI:** `~/.codex/skills/` or `~/.agents/skills/`
- **Cursor:** `.cursor/skills/` or `~/.cursor/skills/`
- **OpenCode:** `~/.config/opencode/skills/` or `~/.agents/skills/`
- **Google Antigravity:** `~/.gemini/antigravity/skills/` or `~/.agents/skills/`

</details>

### 2. Talk Normally — Specra Activates Automatically

| What You Ask Your Agent | Skill Activated | Deterministic Guardrail Run Behind the Scenes |
| --- | --- | --- |
| *"Initialize Specra guardrails and a pre-commit hook in this repo."* | `specra-ship` | `audit_workflow.py --init --install-git-hook` writes `.specra/config.json`, updates `.gitignore`, and appends a safe marker-bounded hook |
| *"Add JWT expiry leeway to `src/auth.py` with tests."* | `specra-ship` | Validates `PLAN.md`, verifies tests, runs `--all --json` (scope, secrets, protected paths, blast-radius, `verify_cmd`) |
| *"Fix the flaky timeout failure in `pytest tests/test_auth.py`."* | `specra-debug` | Creates `.specra/debug/<slug>.md` with `--repro-cmd` and `--checkpoint`, trips exit `2` after 2 fails, blocks `--verify-close` until repro exits `0` |
| *"Run the tests and prove this diff didn't skip tests or swallow errors."* | `specra-prove` | Records a SHA-256 working-tree receipt via `prove.py run`, catches zero-test runs and stale edits, and audits 6 rule families via `prove.py audit --json` |
| *"Context is getting full — create a clean handoff so we can resume."* | `specra-handoff` | Runs `generate_handoff.py --compact`, syncs `PLAN.md`, active debug logs, and config, then verifies via `--validate HANDOFF.md` |

---

## Which Skill When? (4-Skill Suite)

| Skill | Use When | Primary Guarantee |
| --- | --- | --- |
| **Specra-Ship** | Planning edits, scoping diffs, scanning secrets, enforcing `protected_paths` / blast-radius | Changes stay inside `PLAN.md` with zero leaked secrets or broken `.env` files |
| **Specra-Debug** | Investigating failing tests, crashes, or regressions | Root-cause discipline with 2-fail circuit-breaker (exit `2`) and non-destructive `--rollback` |
| **Specra-Prove** | Claiming "done" or "tests pass", or auditing diff quality honesty | Live receipt bound to working-tree fingerprint; blocks test tampering, swallowed errors, blanket suppressions, zero-test runs, and placeholder waivers |
| **Specra-Handoff** | Context filling up or pausing multi-step work mid-task | Token-budgeted, copy-ready `## Resume Prompt` synced from `PLAN.md`, debug logs, and `.specra/config.json` |

## Skill Catalog

| Skill | Specification | Deterministic Script | Core Guardrails |
| --- | --- | --- | --- |
| **Specra-Ship** | [`skills/specra-ship/SKILL.md`](skills/specra-ship/SKILL.md) | [`audit_workflow.py`](skills/specra-ship/scripts/audit_workflow.py) | `--init`, `--plan`, `--scope-check`, `--pre-ship`, `--all`, `--verify-cmd`, protected paths, blast-radius, secret allowlists, git hook, `--cleanup` |
| **Specra-Debug** | [`skills/specra-debug/SKILL.md`](skills/specra-debug/SKILL.md) | [`debug_session.py`](skills/specra-debug/scripts/debug_session.py) | Slug-isolated `.specra/debug/<slug>.md`, `--repro-cmd` proof-of-fix, `--checkpoint`/`--rollback`, 2-fail circuit-breaker (exit `2`), anti-loop warning |
| **Specra-Prove** | [`skills/specra-prove/SKILL.md`](skills/specra-prove/SKILL.md) · [`README.md`](skills/specra-prove/README.md) | [`prove.py`](skills/specra-prove/scripts/prove.py) | Side-effect-free working-tree proof receipts (`run`, `audit`, `status`, `init`, `clean`), zero-test blocker, 6 rule families (`test_tampering`, `error_swallowing`, `suppression_added`, `unwired_code`, `proof_freshness`, `waiver_audit`) |
| **Specra-Handoff** | [`skills/specra-handoff/SKILL.md`](skills/specra-handoff/SKILL.md) | [`generate_handoff.py`](skills/specra-handoff/scripts/generate_handoff.py) | Cross-skill sync (`PLAN.md` + debug + config), copy-ready `## Resume Prompt`, token budget (`--max-tokens`, `--compact`), lockfile noise filtering, `--validate` |

### `specra-prove` Quick Start

Full reference: [`skills/specra-prove/README.md`](skills/specra-prove/README.md) and [`skills/specra-prove/SKILL.md`](skills/specra-prove/SKILL.md).

```bash
python skills/specra-prove/scripts/prove.py run -- python -m unittest
python skills/specra-prove/scripts/prove.py audit --json
python skills/specra-prove/scripts/prove.py status
python skills/specra-prove/scripts/prove.py init [--force]
python skills/specra-prove/scripts/prove.py clean
```

- **Default execution is `shell=False`:** Pass argv after `--`; only pass `--shell-cmd "<cmd>"` for trusted shell strings needing `&&` or pipelines.
- **Honest threat model:** Defends against accidental shortcuts, stale claims, silent zero-test runs, and blanket suppressions. `integrity_sha256` catches accidental corruption only—not a local adversary with write access to `.git/`. `--no-proof` sets `"proof_status": "SKIPPED_BY_FLAG"` (never `"VALID"`).

---

## Real Verified Outputs (`v1.9.0`)

Every sample below is captured directly from running the scripts against temporary real Git repositories.

### 1. `specra-ship` Blocking Drift, Protected Paths, Secrets & Failing Tests (`--all --json`, exit `1`)

```json
{
  "skill": "specra-ship",
  "status": "fail",
  "exit_code": 1,
  "next_action": "Revert protected file edits or re-run with --allow-protected if intentional.",
  "suppressed_secrets": 0,
  "checks": {
    "plan": { "ok": true, "errors": [], "warnings": [] },
    "scope_check": {
      "ok": false,
      "errors": [
        "Scope drift detected outside approved Target Files:",
        "  - Dockerfile",
        "  - src/billing.py"
      ],
      "warnings": []
    },
    "pre_ship": {
      "ok": false,
      "errors": [
        "[FAIL] Protected Path Modified: Dockerfile",
        "Secret pattern (AWS Access Key) in src/auth.py (diff line 15)",
        "Verification command failed (exit 5): ... collected 0 items ... no tests ran in 0.08s"
      ],
      "warnings": [],
      "suppressed_secrets": 0
    }
  },
  "warnings": []
}
```

### 2. `specra-ship` Clean Pass With Auditable Suppression (`--all --json`, exit `0`)

When an intentional test fixture uses `# specra:ignore-secret` (or matches `secret_allowlist_paths` / `secret_allowlist_patterns` in `.specra/config.json`), the suppression count remains visible to reviewers:

```json
{
  "skill": "specra-ship",
  "status": "pass",
  "exit_code": 0,
  "next_action": "Ready to commit and ship.",
  "suppressed_secrets": 1,
  "checks": {
    "plan": { "ok": true, "errors": [], "warnings": [] },
    "scope_check": { "ok": true, "errors": [], "warnings": [] },
    "pre_ship": { "ok": true, "errors": [], "warnings": [], "suppressed_secrets": 1 }
  },
  "errors": [],
  "warnings": []
}
```

### 3. `specra-debug` Circuit-Breaker & Anti-Loop Warning (exit `2`)

```console
$ python skills/specra-debug/scripts/debug_session.py --log-attempt --bug auth-timeout --hypothesis "Retry once" --result fail --evidence "AssertionError"
[ANTI-LOOP WARNING] Consecutive failures modified the exact same file(s): src/auth.py.
You are thrashing on the same code. Halt patching and write a new root-cause hypothesis.
CIRCUIT BREAKER TRIGGERED: 2 consecutive failed fix attempts recorded.
Modified tracked files: src/auth.py
STOP editing code immediately. Run '--rollback --dry-run' to inspect or restore tracked files
to the saved checkpoint, then re-verify a fresh root-cause hypothesis.
Next Action: Run '--rollback --bug auth-timeout --dry-run' to inspect/restore edits, then form a new root-cause hypothesis.
```

### 4. `specra-prove` Catching Stale Proof & Blanket Suppression (`audit --json`, exit `1`)

```json
{
  "overall_status": "BLOCK",
  "proof_status": "STALE",
  "parser_modes": ["python-ast"],
  "findings": [
    {
      "id": "SUPPRESSION_BLANKET",
      "rule": "suppression_added",
      "severity": "BLOCK",
      "confidence": "high",
      "file": "app.py",
      "line": 2,
      "message": "Added blanket suppression (bare # type: ignore).",
      "evidence": "msg = 'hello'  # type: ignore",
      "remediation": "Fix the underlying issue or use a targeted rule code with justification."
    },
    {
      "id": "PROOF_STALE",
      "rule": "proof_freshness",
      "severity": "BLOCK",
      "confidence": "high",
      "file": "<git_dir>/specra-prove/latest.json:default",
      "line": 0,
      "message": "Proof run 'default' is stale relative to live working tree.",
      "evidence": "added: app.py",
      "remediation": "Re-run `prove.py run` after your final edits."
    }
  ],
  "summary": {
    "block_count": 2,
    "warn_count": 0,
    "info_count": 0,
    "waived_count": 0,
    "files_inspected": 3
  },
  "next_action": "Fix every BLOCK finding root cause and re-run `prove.py run` then `prove.py audit`."
}
```

### 5. `specra-handoff` Cross-Skill Compact Sync (`--dry-run --compact`, exit `0`)

````markdown
# Session Handoff

**Generated:** 2026-12-25 19:59:16 UTC
**Branch:** main
**Estimated Tokens:** ~409 tokens

## Resume Prompt
```text
Branch: main
Next Plan Task: Add expiry leeway
Active Debug: auth-timeout (CIRCUIT BREAKER (2 fails)) --repro-cmd ""C:\Users\Yousef Kia\AppData\Local\Programs\Python\Python315\python.exe" -c "import sys; sys.exit(1)""
Modified Files: src/auth.py
```

## Plan Progress
Completed 1 / 2 tasks
Next task: Add expiry leeway

## Active Debug Sessions
- **auth-timeout** [CIRCUIT BREAKER (2 fails)] | latest hypothesis: `Retry once` | repro: `"C:\Users\Yousef Kia\AppData\Local\Programs\Python\Python315\python.exe" -c "import sys; sys.exit(1)"` | checkpoint: `f661cad50ea1`

## Active Guardrails
verify_cmd=`pytest` | max_deleted_lines=300 | 6 protected path(s)

## Working Tree Status
```text
Staged:
  (none)
Unstaged:
  M src/auth.py
Untracked:
  (none)
Omitted 1 noisy/lockfile(s): package-lock.json
```
````

*(The four human decision sections — `Current Objective`, `Verified State`, `Active Blockers`, and `Exact Next Action` — are generated alongside the sections above and validated with `--validate HANDOFF.md`.)*

<details>
<summary><strong>Full CLI flags &amp; <code>.specra/config.json</code> reference</strong></summary>

#### Canonical JSON Flag
All four scripts accept `--json` for pure JSON output on `stdout` with deterministic `next_action` hints (`audit_workflow.py` also keeps `--format json` as a backward-compatible alias). `audit_workflow.py`, `debug_session.py`, and `generate_handoff.py` emit `skill`, `status`, `exit_code`, and `next_action`; `prove.py` emits `schema_version`, `tool`, `version`, `overall_status`, `proof_status`, `findings`, `waived_findings`, `summary`, and `next_action`.

#### `audit_workflow.py` (`specra-ship`)
```bash
python <skill_dir>/scripts/audit_workflow.py --init [--force] [--install-git-hook]
python <skill_dir>/scripts/audit_workflow.py --plan [PLAN.md] [--json]
python <skill_dir>/scripts/audit_workflow.py --scope-check [--plan PLAN.md] [--allow-tests] [--json]
python <skill_dir>/scripts/audit_workflow.py --pre-ship [--strict] [--verify-cmd "<cmd>"] [--skip-verify-cmd] [--allow-protected] [--allow-blast-radius] [--json]
python <skill_dir>/scripts/audit_workflow.py --all [--plan PLAN.md] [--json]
python <skill_dir>/scripts/audit_workflow.py --install-git-hook | --uninstall-git-hook
python <skill_dir>/scripts/audit_workflow.py --cleanup [--dry-run]
```

#### `debug_session.py` (`specra-debug`)
```bash
python <skill_dir>/scripts/debug_session.py --init [--bug SLUG] [--repro-cmd "<cmd>"] [--timeout 60] [--checkpoint] [--json]
python <skill_dir>/scripts/debug_session.py --log-attempt [--bug SLUG] --hypothesis "..." --result pass|fail --evidence "..." [--json]
python <skill_dir>/scripts/debug_session.py --record-failure [--bug SLUG] --hypothesis "..." --evidence "..." [--json]
python <skill_dir>/scripts/debug_session.py --rollback [--bug SLUG] [--dry-run] [--json]
python <skill_dir>/scripts/debug_session.py --verify-close [--bug SLUG] [--purge] [--json]
```

#### `prove.py` (`specra-prove`)
```bash
python <skill_dir>/scripts/prove.py run [--label NAME] [--timeout SEC] [--shell-cmd "<cmd>"] [--allow-zero-tests] [--receipt-path PATH] [--json] [-- <cmd> [args...]]
python <skill_dir>/scripts/prove.py audit [--base REF] [--label NAME] [--max-age-minutes N] [--ignore-docs-for-proof] [--allow-zero-tests] [--no-proof] [--strict] [--strict-wiring] [--allow RULE:GLOB:REASON] [--receipt-path PATH] [--json]
python <skill_dir>/scripts/prove.py status [--label NAME] [--max-age-minutes N] [--ignore-docs-for-proof] [--receipt-path PATH] [--json]
python <skill_dir>/scripts/prove.py init [--force] [--json]
python <skill_dir>/scripts/prove.py clean [--receipt-path PATH] [--json]
```

#### `generate_handoff.py` (`specra-handoff`)
```bash
python <skill_dir>/scripts/generate_handoff.py [--output HANDOFF.md] [--plan PLAN.md] [--compact] [--max-tokens 1500] [--include-noise] [--dry-run] [--json]
python <skill_dir>/scripts/generate_handoff.py --validate HANDOFF.md [--max-tokens 1500] [--json]
```

#### Default `.specra/config.json` (`specra-ship` / `specra-handoff`)
```json
{
  "protected_paths": [
    ".github/workflows/**",
    "migrations/**",
    "Dockerfile*",
    "docker-compose*.yml",
    "package-lock.json",
    "poetry.lock"
  ],
  "secret_allowlist_paths": [],
  "secret_allowlist_patterns": [],
  "max_deleted_lines": 300,
  "verify_cmd": "",
  "verify_timeout": 120
}
```

#### Optional `.specra/prove.json` (`specra-prove`)
```json
{
  "test_globs": [],
  "ignore_globs": [],
  "doc_globs": [],
  "entrypoint_globs": [],
  "labels": {}
}
```

</details>

---

## Compatibility Matrix & Team CI

| Dimension | Supported |
| --- | --- |
| **AI Coding Agents** | Claude Code, OpenAI Codex CLI, Cursor, OpenCode, Google Antigravity |
| **Operating Systems** | Windows (`PowerShell` / `cmd`), macOS, Linux (CI-verified on `ubuntu-latest` and `windows-latest`) |
| **Python Runtime** | **Python 3.11+** standard library only (tested in CI on 3.11, 3.12, and 3.13) |
| **Git Edge Cases** | Subdirectory invocation (`--show-toplevel`), unborn `HEAD` (0 commits), spaced/Unicode filenames, `CRLF` |

### Drop-In GitHub Actions PR Guardrail

Copy [`examples/github-actions/specra-pr-guard.yml`](examples/github-actions/specra-pr-guard.yml) into `.github/workflows/`:

```yaml
- name: Run Specra Pre-Ship Guardrail
  run: python skills/specra-ship/scripts/audit_workflow.py --pre-ship --json
```

---

## Security & Trust Model

- **100% Offline:** Zero outbound network calls, zero telemetry, zero remote APIs.
- **Zero External Dependencies:** Pure Python 3.11+ standard library—no `pip` packages to audit or pin.
- **Local-Only Scope:** Reads and writes strictly inside the current Git repository root and `.specra/` metadata.
- **Safe Non-Destructive Git:** `--checkpoint` uses `git stash create` (never mutates `refs/stash`), `--rollback` supports `--dry-run` and never deletes untracked files or `.specra/` logs, `prove.py` fingerprinting never mutates `.git/index` or writes loose objects into `.git/objects/`, and hooks are marker-bounded and preserve existing user hooks.
- **Honest Threat Model (`specra-prove`):** Defends against accidental agent shortcuts, lazy test tampering, zero-test runs, and stale post-edit claims; `integrity_sha256` catches accidental corruption, not adversarial local writes to `.git/`.

Read [SECURITY.md](SECURITY.md) for the complete trust model and vulnerability reporting guide.

---

## Validation, Contributing & License

```bash
python scripts/validate_repo.py
```

Runs frontmatter checks, line-budget checks, relative-link checks, vendor-neutrality checks, version-consistency checks, all skill unit test suites, and real-Git end-to-end integration tests in `tests/`.

- **Contributing:** [CONTRIBUTING.md](CONTRIBUTING.md)
- **Changelog:** [CHANGELOG.md](CHANGELOG.md)
- **Security:** [SECURITY.md](SECURITY.md)
- **License:** [MIT](LICENSE) © 2026 Yousef Kiamozafari
