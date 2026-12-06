# Contributing to Specra

Thank you for helping make AI coding agent workflows more deterministic, verifiable, and vendor-neutral.

## Design Philosophy

Every Specra skill pairs concise, unambiguous `SKILL.md` instructions with **deterministic Python 3 standard-library guardrails**:

- **Zero External Dependencies:** All scripts under `skills/*/scripts/` must use Python 3.11+ standard library only (`argparse`, `pathlib`, `re`, `subprocess`, `sys`, `json`, `unittest`, etc.). Never add `pip` dependencies.
- **100% Vendor-Neutral:** Skills must work across Claude Code, OpenAI Codex CLI, Cursor, OpenCode, and Google Antigravity. Never reference IDE-specific slash commands or proprietary tools.
- **Cross-Platform:** Support Windows (PowerShell/`cmd`) and POSIX (`bash`/`zsh`) cleanly; normalize `\` and `/` paths before matching.

## Skill Authoring Standards

1. **Naming:** Skill directories and `SKILL.md` YAML `name` fields must use lowercase kebab-case with the `specra-` prefix (e.g., `specra-ship`, `specra-handoff`, `specra-debug`).
2. **Skill-Relative Paths:** `SKILL.md` must instruct agents to resolve scripts relative to `<skill_dir>` (the directory containing `SKILL.md`), never assuming `./scripts/` exists in the user's project root.
3. **Line Budgets:** Keep `SKILL.md` concise and within `scripts/validate_repo.py` limits (`<= 220` lines). Move heavy reference material to `references/`.
4. **Tests Required:** Every script change or new skill must include `unittest` coverage under `skills/<skill>/tests/`.

## Local Verification

1. Fork the repository and create a focused branch:
   ```bash
   git checkout -b feat/your-change
   ```
2. Run the full repository validator and all unit test suites before opening a Pull Request:
   ```bash
   python scripts/validate_repo.py
   ```
   All skill metadata checks, relative link checks, vendor-neutrality checks, and `unittest` suites must exit `0`.

## Pull Request Expectations

- Keep diffs small, focused, and scoped to one skill or infrastructure improvement.
- Include real, observed test output in your PR description.
- Update the Skill Catalog or CLI examples in `README.md` whenever you add a skill or change CLI flags.
