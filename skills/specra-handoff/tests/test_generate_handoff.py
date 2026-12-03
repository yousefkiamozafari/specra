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


if __name__ == "__main__":
    unittest.main()
