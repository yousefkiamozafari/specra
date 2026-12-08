import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "generate_handoff.py"


def run_handoff(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), *args],
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        check=False,
    )


class TestGenerateHandoff(unittest.TestCase):
    def test_dry_run_outside_git_repo_falls_back_gracefully(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            res = run_handoff("--dry-run", cwd=Path(tmp))
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertIn("# Session Handoff", res.stdout)
            self.assertIn("Not a git repository", res.stdout)
            self.assertIn("## Current Objective", res.stdout)
            self.assertIn("## Active Blockers", res.stdout)
            self.assertIn("## Exact Next Action", res.stdout)

    def test_output_writes_file_in_git_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            subprocess.run(["git", "init", "-b", "main"], cwd=repo, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Test User"], cwd=repo, check=True, capture_output=True)
            (repo / "app.py").write_text("x = 1\n", encoding="utf-8")
            subprocess.run(["git", "add", "app.py"], cwd=repo, check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", "initial commit"], cwd=repo, check=True, capture_output=True)
            (repo / "app.py").write_text("x = 2\n", encoding="utf-8")

            out_file = repo / "HANDOFF.md"
            res = run_handoff("--output", str(out_file), cwd=repo)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertTrue(out_file.is_file())
            content = out_file.read_text(encoding="utf-8")
            self.assertIn("**Branch:** main", content)
            self.assertIn("initial commit", content)
            self.assertIn("M app.py", content)

    def test_plan_progress_and_categorized_working_tree(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            subprocess.run(["git", "init", "-b", "main"], cwd=repo, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.email", "t@e.com"], cwd=repo, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True, capture_output=True)
            (repo / "a.py").write_text("a = 1\n", encoding="utf-8")
            (repo / "b.py").write_text("b = 1\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)

            (repo / "a.py").write_text("a = 2\n", encoding="utf-8")
            subprocess.run(["git", "add", "a.py"], cwd=repo, check=True, capture_output=True)
            (repo / "b.py").write_text("b = 2\n", encoding="utf-8")
            (repo / "new_file.py").write_text("c = 3\n", encoding="utf-8")
            (repo / "PLAN.md").write_text(
                "## Objective\nShip v2.\n\n"
                "## Tasks\n"
                "- [x] Inspect code\n"
                "- [ ] Write tests\n"
                "- [ ] Implement feature\n",
                encoding="utf-8",
            )

            res = run_handoff("--dry-run", cwd=repo)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertIn("Completed 1 / 3 tasks", res.stdout)
            self.assertIn("Write tests", res.stdout)
            self.assertIn("Staged:", res.stdout)
            self.assertIn("Unstaged:", res.stdout)
            self.assertIn("Untracked:", res.stdout)
            self.assertIn("new_file.py", res.stdout)

    def test_validate_handoff_modes_and_token_budget_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            valid = Path(tmp) / "HANDOFF_OK.md"
            valid.write_text(
                "# Session Handoff\n\n"
                "## Current Objective\nFinish auth middleware.\n\n"
                "## Verified State\n10/10 unit tests passed.\n\n"
                "## Active Blockers\nNone\n\n"
                "## Exact Next Action\nRun pytest tests/test_auth.py.\n",
                encoding="utf-8",
            )
            res_ok = run_handoff("--validate", str(valid))
            self.assertEqual(res_ok.returncode, 0, res_ok.stdout + res_ok.stderr)

            placeholder = Path(tmp) / "HANDOFF_TODO.md"
            placeholder.write_text(
                "# Session Handoff\n\n"
                "## Current Objective\n<!-- Fill in: goal -->\n\n"
                "## Verified State\nTBD\n\n"
                "## Active Blockers\nNone\n\n"
                "## Exact Next Action\nRun tests\n",
                encoding="utf-8",
            )
            res_bad = run_handoff("--validate", str(placeholder))
            self.assertEqual(res_bad.returncode, 1)

            bloated = Path(tmp) / "HANDOFF_BIG.md"
            filler = "word " * 1600
            bloated.write_text(
                "# Session Handoff\n\n"
                "## Current Objective\nFinish migration.\n\n"
                f"## Verified State\n{filler}\n\n"
                "## Active Blockers\nNone\n\n"
                "## Exact Next Action\nRun migration.\n",
                encoding="utf-8",
            )
            res_big = run_handoff("--validate", str(bloated))
            self.assertEqual(res_big.returncode, 0, res_big.stdout + res_big.stderr)
            self.assertIn("WARNING", res_big.stdout + res_big.stderr)
            self.assertIn("1500", res_big.stdout + res_big.stderr)

    def test_cross_skill_sync_debug_plan_and_config(self) -> None:
        import json
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            subprocess.run(["git", "init", "-b", "main"], cwd=repo, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.email", "t@e.com"], cwd=repo, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True, capture_output=True)
            (repo / "app.py").write_text("x = 1\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)
            (repo / "app.py").write_text("x = 2\n", encoding="utf-8")

            (repo / ".specra" / "debug" / "archive").mkdir(parents=True)
            (repo / ".specra" / "PLAN.md").write_text(
                "## Objective\nShip JWT.\n\n## Tasks\n- [x] Step 1\n- [ ] Step 2: Implement JWT\n- [ ] Step 3: Tests\n",
                encoding="utf-8",
            )
            (repo / ".specra" / "config.json").write_text(
                json.dumps({"verify_cmd": "pytest", "max_deleted_lines": 200, "protected_paths": ["Dockerfile*"]}),
                encoding="utf-8",
            )
            (repo / ".specra" / "debug" / "auth-bug.md").write_text(
                "# Debug Session: auth-bug\n\n"
                "Repro Command: pytest tests/test_auth.py\n"
                "Checkpoint HEAD: abc123456789\n\n"
                "## Bug Slug\nauth-bug\n\n"
                "## Attempt Log\n"
                "- **Attempt 1** [2026-12-08] | **Result:** `fail` | **Hypothesis:** Bad secret | **Evidence:** 401\n"
                "- **Attempt 2** [2026-12-08] | **Result:** `fail` | **Hypothesis:** Clock skew | **Evidence:** 401\n",
                encoding="utf-8",
            )
            (repo / ".specra" / "debug" / "archive" / "20261208-old.md").write_text(
                "# Debug Session: old-bug\n\n## Bug Slug\nold-bug\n",
                encoding="utf-8",
            )

            res = run_handoff("--dry-run", cwd=repo)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertIn("## Active Debug Sessions", res.stdout)
            self.assertIn("auth-bug", res.stdout)
            self.assertIn("CIRCUIT BREAKER", res.stdout)
            self.assertIn("pytest tests/test_auth.py", res.stdout)
            self.assertIn("abc1234", res.stdout)
            self.assertNotIn("old-bug", res.stdout)
            self.assertIn("Completed 1 / 3 tasks", res.stdout)
            self.assertIn("Step 2: Implement JWT", res.stdout)
            self.assertIn("verify_cmd=`pytest`", res.stdout)
            self.assertIn("max_deleted_lines=200", res.stdout)

    def test_resume_prompt_token_budget_warning_and_compact(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            subprocess.run(["git", "init", "-b", "main"], cwd=repo, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.email", "t@e.com"], cwd=repo, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True, capture_output=True)
            for i in range(15):
                (repo / f"mod_{i}.py").write_text(f"val = {i}\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)
            for i in range(15):
                (repo / f"mod_{i}.py").write_text(f"val = {i + 100}\n", encoding="utf-8")

            out_file = repo / "HANDOFF.md"
            res = run_handoff("--output", str(out_file), "--max-tokens", "10", "--compact", cwd=repo)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            combined = res.stdout + res.stderr
            self.assertIn("[WARN] Token budget exceeded", combined)
            self.assertIn("tokens)", combined)
            content = out_file.read_text(encoding="utf-8")
            self.assertIn("## Resume Prompt", content)
            self.assertIn("tokens", content)

    def test_noise_filtering_excludes_lockfiles_and_dot_specra_unless_included(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            subprocess.run(["git", "init", "-b", "main"], cwd=repo, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.email", "t@e.com"], cwd=repo, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True, capture_output=True)
            (repo / "app.py").write_text("x = 1\n", encoding="utf-8")
            (repo / "package-lock.json").write_text("{}\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)

            (repo / "app.py").write_text("x = 2\n", encoding="utf-8")
            (repo / "package-lock.json").write_text('{"v": 2}\n', encoding="utf-8")
            (repo / ".specra").mkdir()
            (repo / ".specra" / "PLAN.md").write_text("## Tasks\n- [ ] Do work\n", encoding="utf-8")

            r_default = run_handoff("--dry-run", cwd=repo)
            self.assertEqual(r_default.returncode, 0, r_default.stdout + r_default.stderr)
            self.assertIn("Omitted 2 noisy/lockfile(s):", r_default.stdout)
            self.assertIn("app.py", r_default.stdout)

            r_inc = run_handoff("--dry-run", "--include-noise", cwd=repo)
            self.assertEqual(r_inc.returncode, 0, r_inc.stdout + r_inc.stderr)
            self.assertNotIn("Omitted", r_inc.stdout)

    def test_v17_json_contract_and_next_action_hints(self) -> None:
        import json
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            out_file = repo / "HANDOFF.md"
            r_warn = run_handoff("--output", str(out_file), "--max-tokens", "10", "--json", cwd=repo)
            self.assertEqual(r_warn.returncode, 0, r_warn.stdout + r_warn.stderr)
            p_warn = json.loads(r_warn.stdout)
            self.assertEqual(p_warn["skill"], "specra-handoff")
            self.assertEqual(p_warn["status"], "warn")
            self.assertEqual(p_warn["exit_code"], 0)
            self.assertTrue(p_warn["token_budget_exceeded"])
            self.assertIn("--compact", p_warn["next_action"])
            self.assertIn("resume_prompt", p_warn)

            bad = repo / "BAD.md"
            bad.write_text("## Current Objective\nTBD\n", encoding="utf-8")
            r_fail = run_handoff("--validate", str(bad), "--json", cwd=repo)
            self.assertEqual(r_fail.returncode, 1)
            p_fail = json.loads(r_fail.stdout)
            self.assertEqual(p_fail["skill"], "specra-handoff")
            self.assertEqual(p_fail["status"], "fail")
            self.assertEqual(p_fail["exit_code"], 1)
            self.assertTrue(p_fail["next_action"])


if __name__ == "__main__":
    unittest.main()
