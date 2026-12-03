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


if __name__ == "__main__":
    unittest.main()
