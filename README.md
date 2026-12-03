# Specra

**Deterministic, vendor-neutral workflow skills for AI coding agents — plan cleanly, ship without drift or leaked secrets, hand off context, and debug from root cause.**

[![CI](https://github.com/yousefkiamozafari/specra/actions/workflows/ci.yml/badge.svg)](https://github.com/yousefkiamozafari/specra/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

Specra follows the open `SKILL.md` standard with zero external Python dependencies (Python 3.11+ standard library only) and works across **Claude Code**, **OpenAI Codex CLI**, **Cursor**, **OpenCode**, and **Google Antigravity**.

## Skill Catalog

| Skill | Slug | Problem Solved | Deterministic Script |
| --- | --- | --- | --- |
| **Specra-Ship** | `specra-ship` | Prevents blind edits, scope drift, leaked secrets, and debug leftovers | `skills/specra-ship/scripts/audit_workflow.py` |
| **Specra-Handoff** | `specra-handoff` | Captures clean git state and next actions before context runs out | `skills/specra-handoff/scripts/generate_handoff.py` |
| **Specra-Debug** | `specra-debug` | Bans trial-and-error edits; enforces 4-phase root-cause debugging | — |

## See It in Action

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
# 1. Validate PLAN.md before coding
python <skill_dir>/scripts/audit_workflow.py --plan PLAN.md

# 2. Check scope drift (optionally allowing unlisted test files)
python <skill_dir>/scripts/audit_workflow.py --scope-check --plan PLAN.md
python <skill_dir>/scripts/audit_workflow.py --scope-check --plan PLAN.md --allow-tests

# 3. Scan added diff lines for secrets and debug markers (--strict fails on warnings)
python <skill_dir>/scripts/audit_workflow.py --pre-ship
python <skill_dir>/scripts/audit_workflow.py --pre-ship --strict

# 4. Generate HANDOFF.md
python <skill_dir>/scripts/generate_handoff.py --output HANDOFF.md
```

## Repository Validation

Run all skill metadata checks, relative link checks, vendor-neutrality checks, and unit tests:

```bash
python scripts/validate_repo.py
```

## License

[MIT](LICENSE) © 2026 Yousef Kiamozafari
