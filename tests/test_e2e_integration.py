"""End-to-end real-Git integration tests for Specra v1.8.0 (no mocked git)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
AUDIT = REPO_ROOT / "skills" / "specra-ship" / "scripts" / "audit_workflow.py"
DEBUG = REPO_ROOT / "skills" / "specra-debug" / "scripts" / "debug_session.py"
HANDOFF = REPO_ROOT / "skills" / "specra-handoff" / "scripts" / "generate_handoff.py"


def run_script(script: Path, *args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(script), *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def init_git_repo(repo: Path, commit: bool = True) -> None:
    subprocess.run(["git", "init", "-b", "main"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "e2e@example.com"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Specra E2E"], cwd=repo, check=True, capture_output=True)
    if commit:
        (repo / "src").mkdir(exist_ok=True)
        (repo / "src" / "app.py").write_text("def run():\n    return 1\n", encoding="utf-8")
        (repo / "src" / "billing.py").write_text("def charge():\n    return 10\n", encoding="utf-8")
        (repo / "Dockerfile").write_text("FROM python:3.12\n", encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "chore: baseline repo"], cwd=repo, check=True, capture_output=True)


class TestSpecraE2E(unittest.TestCase):
    def test_ship_full_lifecycle_and_secret_allowlist_auditability(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_git_repo(repo)
            (repo / "pyproject.toml").write_text("[project]\nname='e2e'\n", encoding="utf-8")

            # 1. --init bootstrap (commit baseline config files before task work)
            r_init = run_script(AUDIT, "--init", cwd=repo)
            self.assertEqual(r_init.returncode, 0, r_init.stdout + r_init.stderr)
            cfg_path = repo / ".specra" / "config.json"
            self.assertTrue(cfg_path.is_file())
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            self.assertIn("secret_allowlist_paths", cfg)
            self.assertIn("secret_allowlist_patterns", cfg)
            subprocess.run(["git", "add", "pyproject.toml", ".gitignore"], cwd=repo, check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", "chore: track pyproject and gitignore"], cwd=repo, check=True, capture_output=True)

            # Configure verify_cmd & secret allowlists
            ok_cmd = f'"{sys.executable}" -c "import sys; sys.exit(0)"'
            cfg["verify_cmd"] = ok_cmd
            cfg["secret_allowlist_paths"] = ["fixtures/**"]
            cfg["secret_allowlist_patterns"] = ["ALLOWLISTED_DEMO_TOKEN_[0-9]{16}"]
            cfg_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")

            # 2. Valid PLAN.md
            plan = repo / "PLAN.md"
            plan.write_text(
                "# Plan\n\n"
                "## Objective\nUpdate app return value.\n\n"
                "## Target Files\n- `src/app.py`\n- `fixtures/sample.py`\n\n"
                "## Tasks\n- [ ] Update run()\n\n"
                "## Verification\nRun verify_cmd\n\n"
                "## Acceptance Criteria\nClean pass\n",
                encoding="utf-8",
            )
            self.assertEqual(run_script(AUDIT, "--plan", str(plan), cwd=repo).returncode, 0)

            # 3. Scope drift block (exit 1)
            (repo / "src" / "billing.py").write_text("def charge():\n    return 99\n", encoding="utf-8")
            r_drift = run_script(AUDIT, "--scope-check", "--json", cwd=repo)
            self.assertEqual(r_drift.returncode, 1)
            p_drift = json.loads(r_drift.stdout)
            self.assertEqual(p_drift["skill"], "specra-ship")
            self.assertEqual(p_drift["exit_code"], 1)
            self.assertIn("src/billing.py", "\n".join(p_drift["errors"]))
            subprocess.run(["git", "checkout", "--", "src/billing.py"], cwd=repo, check=True)

            # 4. Secret leak block -> inline suppression + allowlist path + allowlist pattern
            fake_aws = "AKIA" + "IOSFODNN7EXAMPLE"
            (repo / "src" / "app.py").write_text(f'BAD = "{fake_aws}"\n', encoding="utf-8")
            r_sec = run_script(AUDIT, "--pre-ship", "--json", cwd=repo)
            self.assertEqual(r_sec.returncode, 1)
            self.assertIn("Secret pattern", "\n".join(json.loads(r_sec.stdout)["errors"]))

            (repo / "fixtures").mkdir()
            (repo / "fixtures" / "sample.py").write_text(f'FIXTURE = "{fake_aws}"\n', encoding="utf-8")
            (repo / "src" / "app.py").write_text(
                f'INLINE = "{fake_aws}"  # specra:ignore-secret\n'
                'DEMO_TOKEN = "ALLOWLISTED_DEMO_TOKEN_1234567890123456"\n'
                "def run():\n    return 2\n",
                encoding="utf-8",
            )
            # Track fixture with add so diff picks it up cleanly
            subprocess.run(["git", "add", "fixtures/sample.py"], cwd=repo, check=True)
            r_sup = run_script(AUDIT, "--pre-ship", "--json", cwd=repo)
            self.assertEqual(r_sup.returncode, 0, r_sup.stdout + r_sup.stderr)
            p_sup = json.loads(r_sup.stdout)
            self.assertEqual(p_sup["suppressed_secrets"], 3)  # inline + allowlist path + allowlist pattern
            self.assertEqual(p_sup["checks"]["pre_ship"]["suppressed_secrets"], 3)

            # 5. Protected path block (secret_allowlist_paths does NOT weaken protected_paths)
            (repo / "Dockerfile").write_text("FROM python:3.13\n", encoding="utf-8")
            r_prot = run_script(AUDIT, "--pre-ship", "--json", cwd=repo)
            self.assertEqual(r_prot.returncode, 1)
            self.assertIn("Protected Path Modified", "\n".join(json.loads(r_prot.stdout)["errors"]))
            subprocess.run(["git", "checkout", "--", "Dockerfile"], cwd=repo, check=True)

            # 6. Clean --all --json pass with --verify-cmd
            r_all = run_script(AUDIT, "--all", "--json", cwd=repo)
            self.assertEqual(r_all.returncode, 0, r_all.stdout + r_all.stderr)
            p_all = json.loads(r_all.stdout)
            self.assertEqual(p_all["status"], "pass")
            self.assertEqual(p_all["exit_code"], 0)
            self.assertEqual(p_all["skill"], "specra-ship")

    def test_debug_full_lifecycle_checkpoint_circuit_breaker_rollback_and_close(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_git_repo(repo)
            (repo / "notes.txt").write_text("untracked user note\n", encoding="utf-8")
            repro = f'"{sys.executable}" -c "import sys, pathlib; sys.exit(0 if \'return 42\' in pathlib.Path(\'src/app.py\').read_text() else 1)"'

            r_init = run_script(DEBUG, "--init", "--bug", "wrong-answer", "--repro-cmd", repro, "--checkpoint", "--json", cwd=repo)
            self.assertEqual(r_init.returncode, 1)
            self.assertEqual(json.loads(r_init.stdout)["bug"], "wrong-answer")

            (repo / "src" / "app.py").write_text("def run():\n    return 2\n", encoding="utf-8")
            r1 = run_script(DEBUG, "--log-attempt", "--bug", "wrong-answer", "--hypothesis", "Try 2", "--result", "fail", "--evidence", "still 1", "--json", cwd=repo)
            self.assertEqual(r1.returncode, 0)

            (repo / "src" / "app.py").write_text("def run():\n    return 3\n", encoding="utf-8")
            r2 = run_script(DEBUG, "--log-attempt", "--bug", "wrong-answer", "--hypothesis", "Try 3", "--result", "fail", "--evidence", "still fails", "--json", cwd=repo)
            self.assertEqual(r2.returncode, 2)
            p2 = json.loads(r2.stdout)
            self.assertTrue(p2["circuit_breaker_tripped"])
            self.assertTrue(p2["anti_loop_warning"])

            # Dry-run & real rollback preserve untracked notes.txt
            r_dry = run_script(DEBUG, "--rollback", "--bug", "wrong-answer", "--dry-run", cwd=repo)
            self.assertEqual(r_dry.returncode, 0)
            self.assertIn("return 3", (repo / "src" / "app.py").read_text(encoding="utf-8"))

            r_rb = run_script(DEBUG, "--rollback", "--bug", "wrong-answer", cwd=repo)
            self.assertEqual(r_rb.returncode, 0)
            self.assertIn("return 1", (repo / "src" / "app.py").read_text(encoding="utf-8"))
            self.assertEqual((repo / "notes.txt").read_text(encoding="utf-8"), "untracked user note\n")

            # Apply real fix & verify-close archives
            (repo / "src" / "app.py").write_text("def run():\n    return 42\n", encoding="utf-8")
            state = repo / ".specra" / "debug" / "wrong-answer.md"
            text = state.read_text(encoding="utf-8")
            text = text.replace("## Confirmed Root Cause\nTBD", "## Confirmed Root Cause\nHardcoded 1 instead of 42.")
            text = text.replace("## Regression Test\nTBD", "## Regression Test\nRepro cmd checks return 42.")
            state.write_text(text, encoding="utf-8")
            run_script(DEBUG, "--log-attempt", "--bug", "wrong-answer", "--hypothesis", "Return 42", "--result", "pass", "--evidence", "exited 0", cwd=repo)

            r_close = run_script(DEBUG, "--verify-close", "--bug", "wrong-answer", "--json", cwd=repo)
            self.assertEqual(r_close.returncode, 0, r_close.stdout + r_close.stderr)
            self.assertFalse(state.exists())
            self.assertEqual(len(list((repo / ".specra" / "debug" / "archive").glob("*-wrong-answer.md"))), 1)

    def test_handoff_cross_skill_compact_sync_and_validate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_git_repo(repo)
            run_script(AUDIT, "--init", cwd=repo)
            subprocess.run(["git", "add", ".gitignore"], cwd=repo, check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", "chore: track gitignore"], cwd=repo, check=True, capture_output=True)
            (repo / ".specra" / "PLAN.md").write_text(
                "## Objective\nSync test.\n\n## Tasks\n- [x] Init\n- [ ] Wire retry logic\n",
                encoding="utf-8",
            )
            run_script(DEBUG, "--init", "--bug", "timeout-retry", "--checkpoint", cwd=repo)
            (repo / "src" / "app.py").write_text("def run():\n    return 7\n", encoding="utf-8")

            out_file = repo / "HANDOFF.md"
            r_gen = run_script(HANDOFF, "--output", str(out_file), "--compact", "--json", cwd=repo)
            self.assertEqual(r_gen.returncode, 0, r_gen.stdout + r_gen.stderr)
            p_gen = json.loads(r_gen.stdout)
            self.assertEqual(p_gen["skill"], "specra-handoff")
            self.assertEqual(p_gen["active_debug_count"], 1)
            self.assertIn("Wire retry logic", p_gen["resume_prompt"])
            self.assertIn("timeout-retry", p_gen["resume_prompt"])

            # Replace decision comment placeholders and validate
            content = out_file.read_text(encoding="utf-8")
            content = content.replace("<!-- Fill in: 1-2 sentences describing the exact goal of this session. -->", "Finish retry logic.")
            content = content.replace("<!-- Fill in: Only facts, file paths, and test/command outputs directly observed in this session. -->", "src/app.py updated locally.")
            content = content.replace("<!-- Fill in: Any failing tests, missing credentials, or unresolved decisions. Write \"None\" if unblocked. -->", "None")
            content = content.replace("<!-- Fill in: The single concrete next command or edit to resume immediately. -->", "Implement backoff in src/app.py.")
            out_file.write_text(content, encoding="utf-8")

            r_val = run_script(HANDOFF, "--validate", str(out_file), "--json", cwd=repo)
            self.assertEqual(r_val.returncode, 0, r_val.stdout + r_val.stderr)
            self.assertEqual(json.loads(r_val.stdout)["status"], "pass")

    def test_edge_cases_unborn_repo_subdirectory_and_unicode_spaces(self) -> None:
        # 1. Unborn repo (0 commits)
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_git_repo(repo, commit=False)
            (repo / "hello.py").write_text("x = 1\n", encoding="utf-8")
            r_ship = run_script(AUDIT, "--pre-ship", "--json", cwd=repo)
            self.assertEqual(r_ship.returncode, 0, r_ship.stdout + r_ship.stderr)
            r_ho = run_script(HANDOFF, "--dry-run", "--json", cwd=repo)
            self.assertEqual(r_ho.returncode, 0, r_ho.stdout + r_ho.stderr)
            r_dbg = run_script(DEBUG, "--init", "--bug", "unborn", "--checkpoint", "--json", cwd=repo)
            self.assertEqual(r_dbg.returncode, 1)
            self.assertIn("no commits", " ".join(json.loads(r_dbg.stdout)["messages"]).lower())

        # 2. Subdirectory execution + filenames with spaces, parentheses, and Unicode
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_git_repo(repo)
            weird_dir = repo / "src" / "auth (v2)"
            weird_dir.mkdir(parents=True)
            weird_file = weird_dir / "tökën file.py"
            weird_file.write_text("VALUE = 1\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", "add spaced unicode file"], cwd=repo, check=True, capture_output=True)

            run_script(AUDIT, "--init", cwd=repo)
            subprocess.run(["git", "add", ".gitignore"], cwd=repo, check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", "chore: track gitignore"], cwd=repo, check=True, capture_output=True)
            (repo / ".specra" / "PLAN.md").write_text(
                "## Objective\nUpdate unicode file.\n\n"
                "## Target Files\n- `src/auth (v2)/tökën file.py`\n\n"
                "## Tasks\n- [ ] Update VALUE\n\n"
                "## Verification\nRun diff\n\n"
                "## Acceptance Criteria\nPass\n",
                encoding="utf-8",
            )
            weird_file.write_text("VALUE = 2\n", encoding="utf-8")

            # Run from nested subdirectory!
            r_sub_ship = run_script(AUDIT, "--all", "--json", cwd=weird_dir)
            self.assertEqual(r_sub_ship.returncode, 0, r_sub_ship.stdout + r_sub_ship.stderr)

            r_sub_ho = run_script(HANDOFF, "--dry-run", "--json", cwd=weird_dir)
            self.assertEqual(r_sub_ho.returncode, 0, r_sub_ho.stdout + r_sub_ho.stderr)
            self.assertIn("tökën file.py", json.loads(r_sub_ho.stdout)["resume_prompt"])

            r_sub_dbg = run_script(DEBUG, "--init", "--bug", "sub-bug", "--checkpoint", "--json", cwd=weird_dir)
            self.assertEqual(r_sub_dbg.returncode, 0, r_sub_dbg.stdout + r_sub_dbg.stderr)
            self.assertTrue((repo / ".specra" / "debug" / "sub-bug.md").is_file())


if __name__ == "__main__":
    unittest.main()
