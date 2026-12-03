---
name: specra-handoff
description: Use when a session grows long, context is nearly full, or work pauses mid-task and must resume cleanly in a fresh session.
---

# Specra-Handoff

Create a concise, verifiable `HANDOFF.md` snapshot so the next session resumes without losing state or re-discovering context.

> **Path Resolution:** Resolve `<skill_dir>` as the directory containing this `SKILL.md` file. Never assume `./scripts/` exists in the target project root.

## When to Use

- Context window is filling up during an active multi-step task.
- Switching branches, machines, or pausing work mid-implementation.
- Handing an in-progress task to another agent or teammate.

## Workflow

1. **Generate the git snapshot:**
   ```bash
   python <skill_dir>/scripts/generate_handoff.py --output HANDOFF.md
   ```
   Use `--dry-run` to preview the output without writing a file. The script uses [templates/handoff-template.md](templates/handoff-template.md) and falls back cleanly if run outside a git repository.

2. **Fill in the decision fields in `HANDOFF.md`:**
   - **Current Objective:** 1–2 sentences stating the exact goal.
   - **Active Blockers:** Failing checks, missing inputs, or open decisions (or `None`).
   - **Exact Next Action:** The single concrete command or file edit to execute first on resume.

3. **Verify factual accuracy:**
   - Only list test results, file paths, and errors directly observed in this session.
   - Never fabricate passing checks or unverified state.
