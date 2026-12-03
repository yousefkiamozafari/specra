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

## Installation

### Quick Install (All Supported Agents)

```bash
npx skills add yousefkiamozafari/specra
```

### Manual Installation

Clone or copy the `skills/` directories into your agent's skills path:

- **Claude Code:** `~/.claude/skills/` (or `.claude/skills/` in your project)
- **OpenAI Codex CLI:** `~/.codex/skills/` or `~/.agents/skills/`
- **Cursor:** `.cursor/skills/` or `~/.cursor/skills/`
- **Google Antigravity:** `~/.gemini/antigravity/skills/` or `~/.agents/skills/`

## CLI Usage Examples

All scripts resolve relative to their skill directory (`<skill_dir>`):

### 1. Validate `PLAN.md` (`Specra-Ship`)

```bash
python skills/specra-ship/scripts/audit_workflow.py --plan PLAN.md
```

### 2. Check Scope Drift (`Specra-Ship`)

```bash
python skills/specra-ship/scripts/audit_workflow.py --scope-check --plan PLAN.md
# Allow new test files outside Target Files:
python skills/specra-ship/scripts/audit_workflow.py --scope-check --plan PLAN.md --allow-tests
```

### 3. Pre-Ship Secret & Debug Scan (`Specra-Ship`)

```bash
python skills/specra-ship/scripts/audit_workflow.py --pre-ship
# Fail on any debug warning (TODO, FIXME, print, console.log):
python skills/specra-ship/scripts/audit_workflow.py --pre-ship --strict
```

### 4. Generate Session Handoff (`Specra-Handoff`)

```bash
python skills/specra-handoff/scripts/generate_handoff.py --output HANDOFF.md
# Preview to stdout without writing a file:
python skills/specra-handoff/scripts/generate_handoff.py --dry-run
```

## Repository Validation

Run all skill metadata checks, link checks, vendor-neutrality checks, and unit tests:

```bash
python scripts/validate_repo.py
```

## License

[MIT](LICENSE) © 2026 Yousef Kiamozafari
