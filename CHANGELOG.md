# Changelog

All notable changes to **Specra** are documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.9.0] - 2026-12-28

### Added
- **`specra-prove` Skill:** Deterministic, offline, zero-dependency verification-proof and quality-honesty guardrail (`skills/specra-prove/scripts/prove.py`) featuring side-effect-free working-tree fingerprinting inside `<git_dir>/specra-prove/latest.json`, multi-label proof receipts (`run`, `status`, `clean`, `init`, `audit`), silent-green zero-test detection, dual-tier parsing (`python-ast` + `lexical-heuristic`), all 6 rule families (`test_tampering`, `error_swallowing`, `suppression_added`, `unwired_code`, `proof_freshness`, `waiver_audit`), anti-abuse waivers, and an offline real-Git `unittest` suite.

### Changed
- **4-Skill Documentation & Animated Visual Parity:** Updated root `README.md` (overview, manual install list, agent-prompt table, "Which Skill When?" matrix, `specra-prove` quick start, real captured `prove.py audit --json` sample, CLI & `.specra/prove.json` reference, and threat model) and extended `assets/specra-hero.svg`, `assets/specra-workflow.svg` (4-pillar architecture), and `assets/specra-live-demo.svg` (4-scene 28s terminal demo) to full 4-skill parity (`v1.9.0`).

## [1.8.0] - 2026-12-25

### Added
- **Secret Allowlists & Auditability (`specra-ship`):** Added `secret_allowlist_paths` and `secret_allowlist_patterns` to `.specra/config.json` (scoped strictly to secret scanning without weakening `protected_paths`), plus auditable `suppressed_secrets` counts in text notes and `--json` output.
- **Real-Git E2E Integration Tests:** Added `tests/test_e2e_integration.py` covering full real-Git lifecycles for all three skills plus unborn repo, nested subdirectory, and spaced/Unicode filename edge cases. Discovered automatically by `scripts/validate_repo.py`.
- **Animated Workflow Diagram:** Added `assets/specra-workflow.svg` (4-stage guardrail pipeline) and upgraded `assets/specra-hero.svg` and `assets/specra-live-demo.svg`.
- **Project Governance & Security Docs:** Added `SECURITY.md` and `CHANGELOG.md`.

### Changed
- **Canonical `--json` Contract:** Standardized `--json` examples across `SKILL.md`s, `README.md`, and `examples/github-actions/specra-pr-guard.yml` (keeping `--format json` as a backward-compatible alias in `audit_workflow.py`). Added top-level `exit_code` and `suppressed_secrets` to `audit_workflow.py --json`.
- **Real-World Git Edge Cases (All 3 Scripts):** Added `git rev-parse --show-toplevel` root resolution for nested subdirectory invocations, `-c core.quotepath=false` and header unquoting for filenames with spaces, parentheses, and Unicode characters, UTF-8 `errors="replace"` file I/O everywhere, and safe unborn-`HEAD` handling.
- **Skill Discovery Precision:** Tightened `SKILL.md` frontmatter trigger and non-trigger boundaries across all three skills.
- **Expert `README.md` Rewrite:** Reorganized around agent-first prompts, visual architecture, verified `v1.8.0` outputs, compatibility matrix, collapsible CLI/config references, and security & trust model.

## [1.7.0] - 2026-12-08
- Unified `--json` output and deterministic `Next Action:` self-healing hints across `specra-ship`, `specra-debug`, and `specra-handoff`.
- Added `examples/github-actions/specra-pr-guard.yml`.

## [1.6.0] - 2026-12-08
- Upgraded `specra-handoff` with cross-skill state sync (`PLAN.md` + active debug logs + `.specra/config.json`), copy-ready `## Resume Prompt`, token budget (`--max-tokens`, `--compact`), and lockfile/`.specra/**` noise filtering (`--include-noise`).

## [1.5.0] - 2026-12-08
- Added `.specra/config.json`, one-step `--init` bootstrapper, Protected Paths, Blast-Radius `max_deleted_lines` guardrail, and `--verify-cmd` gate to `specra-ship`.

## [1.4.0] - 2026-12-08
- Upgraded `specra-debug` with `--repro-cmd` Proof-of-Fix close gate, non-destructive `--checkpoint` / `--rollback` (`--dry-run`), and Anti-Loop thrashing detection.

## [1.3.0] - 2026-12-06
- Added `--install-git-hook` / `--uninstall-git-hook`, slug-isolated `.specra/debug/<slug>.md` with auto-archive/`--purge`, secret false-positive hardening (`# specra:ignore-secret`), and `.specra/` workspace isolation with `--cleanup`.

## [1.2.1] - 2026-12-06
- Added lightweight animated hero and live terminal demo SVGs to `README.md`.

## [1.2.0] - 2026-12-03
- Added glob/untracked/Shannon entropy/`.env`/JSON gates to `specra-ship`, plan progress & `--validate` to `specra-handoff`, and `debug_session.py` with 2-fail circuit breaker to `specra-debug`.

## [1.1.0] - 2026-12-03
- Hardened all three `SKILL.md` files with trigger tables, cross-platform paths, recovery loops, and anti-rationalization rules.

## [1.0.0] - 2026-12-03
- Initial public release of `specra-ship`, `specra-handoff`, and `specra-debug` with `scripts/validate_repo.py` and GitHub Actions CI.
