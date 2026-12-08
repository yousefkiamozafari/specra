<p align="center">
  <img src="assets/specra-hero.svg" alt="Specra — Deterministic Guardrails for AI Coding Agents (Specra-Ship, Specra-Handoff, Specra-Debug)" width="900" />
</p>

<p align="center">
  <a href="https://github.com/yousefkiamozafari/specra/actions/workflows/ci.yml"><img src="https://github.com/yousefkiamozafari/specra/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="License: MIT" /></a>
</p>

**Deterministic, vendor-neutral workflow skills for AI coding agents — plan cleanly, ship without drift or leaked secrets, hand off context, and debug from root cause.**

Specra follows the open `SKILL.md` standard with zero external Python dependencies (Python 3.11+ standard library only) and works across **Claude Code**, **OpenAI Codex CLI**, **Cursor**, **OpenCode**, and **Google Antigravity**.

## Skill Catalog

| Skill | Slug | Problem Solved | Deterministic Script |
| --- | --- | --- | --- |
| **Specra-Ship** | `specra-ship` | `.specra/config.json` `--init`, protected paths, blast-radius, `--verify-cmd`, scope & secret gates | `skills/specra-ship/scripts/audit_workflow.py` |
| **Specra-Handoff** | `specra-handoff` | Cross-skill state sync (`PLAN.md` + debug + config), copy-ready resume prompt & token budget | `skills/specra-handoff/scripts/generate_handoff.py` |
| **Specra-Debug** | `specra-debug` | Proof-of-Fix `--repro-cmd` gate, safe git `--checkpoint`/`--rollback`, and anti-loop circuit-breaker | `skills/specra-debug/scripts/debug_session.py` |

## See It in Action

<p align="center">
  <img src="assets/specra-live-demo.svg" alt="Specra live 3-scene terminal demo: Scope & Secret Gate, Debug Circuit-Breaker, and Ready to Ship" width="900" />
</p>

Real outputs captured from Specra's zero-dependency Python 3 guardrails:

### 1. Catching Scope Drift (`--scope-check`, exit code `1`)

```console
$ python skills/specra-ship/scripts/audit_workflow.py --scope-check --plan PLAN.md
ERROR: Scope drift detected outside approved Target Files:
  - src/billing.py
```

### 2. Catching a Leaked Secret (`--pre-ship`, exit code `1`)

```console
$ python skills/specra-ship/scripts/audit_workflow.py --pre-ship
ERROR: Secret pattern (AWS Access Key) in src/auth.py (diff line 7)
```

### 3. Generating a Session Handoff Snapshot (`--dry-run`, exit code `0`)

````console
$ python skills/specra-handoff/scripts/generate_handoff.py --dry-run
# Session Handoff

**Generated:** 2026-12-03 11:02:25 UTC
**Branch:** main

## Current Objective
<!-- Fill in: 1-2 sentences describing the exact goal of this session. -->

## Verified State
<!-- Fill in: Only facts, file paths, and test/command outputs directly observed in this session. -->

## Active Blockers
<!-- Fill in: Any failing tests, missing credentials, or unresolved decisions. Write "None" if unblocked. -->

## Exact Next Action
<!-- Fill in: The single concrete next command or edit to resume immediately. -->

## Recent Commits
```text
bc9b736 feat: initial auth and billing modules
```

## Working Tree Status
```text
 M src/auth.py
 M src/billing.py
?? PLAN.md
```

## Diff Summary
```text
 src/auth.py    | 2 +-
 src/billing.py | 2 +-
 2 files changed, 2 insertions(+), 2 deletions(-)
```
````

### 4. Triggering the Debug Circuit-Breaker (`--log-attempt`, exit code `2`)

```console
$ python skills/specra-debug/scripts/debug_session.py --log-attempt --hypothesis "TTL expired early" --result fail --evidence "KeyError persisted"
CIRCUIT BREAKER TRIGGERED: 2 consecutive failed fix attempts recorded.
STOP editing code immediately. Revert speculative changes, re-isolate data flow,
and verify a fresh root-cause hypothesis before attempting another edit.
```

### 5. Unified Gate in JSON Mode (`--all --format json`, exit code `0`)

```console
$ python skills/specra-ship/scripts/audit_workflow.py --all --plan PLAN.md --format json
{
  "status": "pass",
  "checks": {
    "plan": {
      "ok": true,
      "errors": [],
      "warnings": []
    },
    "scope_check": {
      "ok": true,
      "errors": [],
      "warnings": []
    },
    "pre_ship": {
      "ok": true,
      "errors": [],
      "warnings": []
    }
  },
  "errors": [],
  "warnings": []
}
```

## Installation

### Quick Install (All Supported Agents)

```bash
npx skills add yousefkiamozafari/specra
```

> **Windows PowerShell note:** If PowerShell blocks `npx.ps1` due to `ExecutionPolicy`, run via `cmd /c npx skills add yousefkiamozafari/specra`.

### Manual Installation

Clone or copy the `skills/` directories into your agent's skills path:

- **Claude Code:** `~/.claude/skills/` (or `.claude/skills/` in your project)
- **OpenAI Codex CLI:** `~/.codex/skills/` or `~/.agents/skills/`
- **Cursor:** `.cursor/skills/` or `~/.cursor/skills/`
- **OpenCode:** `~/.config/opencode/skills/` or `~/.agents/skills/`
- **Google Antigravity:** `~/.gemini/antigravity/skills/` or `~/.agents/skills/`

## CLI Usage Examples

All scripts resolve relative to their skill directory (`<skill_dir>`):

```bash
# 0. One-step project bootstrap (.specra/config.json + .gitignore + pre-commit hook)
python <skill_dir>/scripts/audit_workflow.py --init --install-git-hook

# 1. Validate PLAN.md before coding
python <skill_dir>/scripts/audit_workflow.py --plan PLAN.md

# 2. Check scope drift (optionally allowing unlisted test files)
python <skill_dir>/scripts/audit_workflow.py --scope-check --plan PLAN.md
python <skill_dir>/scripts/audit_workflow.py --scope-check --plan PLAN.md --allow-tests

# 3. Scan added diff lines for secrets and debug markers (--strict fails on warnings)
python <skill_dir>/scripts/audit_workflow.py --pre-ship
python <skill_dir>/scripts/audit_workflow.py --pre-ship --strict
python <skill_dir>/scripts/audit_workflow.py --install-git-hook
python <skill_dir>/scripts/audit_workflow.py --cleanup --dry-run

# 4. Generate and validate HANDOFF.md (syncs PLAN.md, active debug logs, and config)
python <skill_dir>/scripts/generate_handoff.py --output HANDOFF.md --compact
python <skill_dir>/scripts/generate_handoff.py --validate HANDOFF.md

# 5. Track a debugging session with Proof-of-Fix, safe git rollback, and 2-fail circuit-breaker
python <skill_dir>/scripts/debug_session.py --init --bug cache-race --repro-cmd "pytest tests/test_cache.py" --checkpoint
python <skill_dir>/scripts/debug_session.py --log-attempt --bug cache-race --hypothesis "Race on key" --result pass --evidence "5/5 tests pass"
python <skill_dir>/scripts/debug_session.py --rollback --bug cache-race --dry-run
python <skill_dir>/scripts/debug_session.py --verify-close --bug cache-race
```

## Team CI / GitHub Actions

Drop [examples/github-actions/specra-pr-guard.yml](examples/github-actions/specra-pr-guard.yml) into your repository's `.github/workflows/` directory to enforce `--pre-ship --json` (protected paths, blast-radius, secrets, `.env` leaks, and optional `verify_cmd` from `.specra/config.json`) on every Pull Request with zero `pip` installs.

## Repository Validation

Run all skill metadata checks, relative link checks, vendor-neutrality checks, and unit tests:

```bash
python scripts/validate_repo.py
```

## Contributing

Contributions, bug reports, and deterministic skill proposals are welcome! Please read [CONTRIBUTING.md](CONTRIBUTING.md) and ensure `python scripts/validate_repo.py` exits `0` before opening a Pull Request.

## License

[MIT](LICENSE) © 2026 Yousef Kiamozafari
