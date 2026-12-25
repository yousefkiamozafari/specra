# Security Policy

## Trust & Execution Model

Specra is designed to be auditable, minimal, and safe to run inside production repositories and CI pipelines:

- **Offline-First & Zero Network Access:** None of Specra's Python scripts make outbound HTTP requests, phone home, or collect telemetry.
- **Zero External Dependencies:** Every script under `skills/*/scripts/` and `scripts/` uses the **Python 3.11+ standard library only**—no `pip` packages, no third-party wheels, and no hidden runtime downloads.
- **Local-Only Scope:** All reads and writes are strictly scoped to the current Git repository (resolved via `git rev-parse --show-toplevel`), explicit CLI file paths, and local `.specra/` metadata.
- **Non-Destructive Git Operations:**
  - `specra-debug --checkpoint` uses `git stash create` (a dangling commit) and never mutates the user's stash stack (`refs/stash`).
  - `specra-debug --rollback` supports `--dry-run`, restores only tracked files modified since the checkpoint, never runs `git clean -fd`, never deletes untracked user files or `.specra/` logs, and never force-pushes or mutates remotes.
  - `specra-ship --install-git-hook` writes a marker-bounded block (`# >>> SPECRA-PRE-COMMIT-START >>>`) and preserves existing user-defined hook logic.
  - `specra-ship --cleanup` removes only known workflow artifacts (`PLAN.md`, `HANDOFF.md`, `.specra/PLAN.md`, `.specra/HANDOFF.md`, and empty `.specra/` subdirectories).
- **Subprocess Execution Notice:** `--verify-cmd` (`specra-ship`) and `--repro-cmd` (`specra-debug`) intentionally execute user-provided shell commands configured by the user or `.specra/config.json`. Review `.specra/config.json` in untrusted repositories before running `--pre-ship` or `--all` (or pass `--skip-verify-cmd`).

## Supported Versions

| Version | Supported |
| --- | --- |
| `1.8.x` | Yes |
| `< 1.8.0` | Upgrade to latest release |

## Reporting a Vulnerability

If you discover a security issue (such as a secret-scanner bypass, unsafe path handling, or unintended file deletion):

1. **Do not** open a public GitHub Issue containing exploit details or real credentials.
2. Report it privately using GitHub Security Advisories at https://github.com/yousefkiamozafari/specra/security/advisories/new.
3. Include the affected script/version, OS and Python version, minimal reproduction steps, and observed vs. expected behavior.
