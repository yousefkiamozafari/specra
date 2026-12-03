import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "audit_workflow.py"


def run_audit(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), *args],
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        check=False,
    )


class TestPlanValidation(unittest.TestCase):
    def test_valid_plan_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            plan = Path(tmp) / "PLAN.md"
            plan.write_text(
                "# Plan\n\n"
                "## Objective\nAdd user token validation.\n\n"
                "## Target Files\n- `src/auth.py`\n- `tests/test_auth.py`\n\n"
                "## Tasks\n- [ ] Add token expiry check\n\n"
                "## Verification\nRun `python -m unittest`\n\n"
                "## Acceptance Criteria\nAll auth tests pass.\n",
                encoding="utf-8",
            )
            res = run_audit("--plan", str(plan))
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_missing_plan_file_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            res = run_audit("--plan", str(Path(tmp) / "NONEXISTENT.md"))
            self.assertEqual(res.returncode, 1)

    def test_missing_required_section_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            plan = Path(tmp) / "PLAN.md"
            plan.write_text(
                "## Objective\nFix bug.\n\n"
                "## Target Files\n- `app.py`\n",
                encoding="utf-8",
            )
            res = run_audit("--plan", str(plan))
            self.assertEqual(res.returncode, 1)
            self.assertIn("Tasks", res.stdout + res.stderr)

    def test_placeholder_rejected_with_line_number(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            plan = Path(tmp) / "PLAN.md"
            plan.write_text(
                "## Objective\nFix parser.\n\n"
                "## Target Files\n- `parser.py`\n\n"
                "## Tasks\n- [ ] TBD\n\n"
                "## Verification\nRun tests\n\n"
                "## Acceptance Criteria\nTests pass\n",
                encoding="utf-8",
            )
            res = run_audit("--plan", str(plan))
            self.assertEqual(res.returncode, 1)
            output = res.stdout + res.stderr
            self.assertIn("Line 8", output)
            self.assertIn("TBD", output)


class TestScopeCheck(unittest.TestCase):
    def _write_plan(self, directory: Path) -> Path:
        plan = directory / "PLAN.md"
        plan.write_text(
            "## Objective\nUpdate module.\n\n"
            "## Target Files\n- `src/app.py` — main logic\n\n"
            "## Tasks\n- [ ] Update app\n\n"
            "## Verification\nRun tests\n\n"
            "## Acceptance Criteria\nClean diff\n",
            encoding="utf-8",
        )
        return plan

    def test_clean_scope_passes_and_allows_plan_md(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            plan = self._write_plan(Path(tmp))
            res = run_audit(
                "--scope-check",
                "--plan",
                str(plan),
                "--changed-files",
                "src/app.py,PLAN.md",
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_scope_drift_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            plan = self._write_plan(Path(tmp))
            res = run_audit(
                "--scope-check",
                "--plan",
                str(plan),
                "--changed-files",
                "src/app.py,src/unrelated.py",
            )
            self.assertEqual(res.returncode, 1)
            self.assertIn("src/unrelated.py", res.stdout + res.stderr)

    def test_allow_tests_permits_test_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            plan = self._write_plan(Path(tmp))
            res = run_audit(
                "--scope-check",
                "--plan",
                str(plan),
                "--changed-files",
                "src/app.py,tests/test_app.py",
                "--allow-tests",
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)


class TestPreShip(unittest.TestCase):
    def test_secret_detected_in_test_file_fails(self) -> None:
        fake_aws = "AKIA" + "IOSFODNN7EXAMPLE"
        diff = (
            "diff --git a/tests/test_auth.py b/tests/test_auth.py\n"
            "+++ b/tests/test_auth.py\n"
            f'+API_KEY = "{fake_aws}"\n'
        )
        with tempfile.TemporaryDirectory() as tmp:
            diff_file = Path(tmp) / "changes.diff"
            diff_file.write_text(diff, encoding="utf-8")
            res = run_audit("--pre-ship", "--diff-file", str(diff_file))
            self.assertEqual(res.returncode, 1)
            self.assertIn("Secret", res.stdout + res.stderr)

    def test_allow_secret_pragma_skips_false_positive(self) -> None:
        fake_aws = "AKIA" + "IOSFODNN7EXAMPLE"
        diff = (
            "diff --git a/tests/test_auth.py b/tests/test_auth.py\n"
            "+++ b/tests/test_auth.py\n"
            f'+API_KEY = "{fake_aws}"  # audit: allow-secret\n'
        )
        with tempfile.TemporaryDirectory() as tmp:
            diff_file = Path(tmp) / "changes.diff"
            diff_file.write_text(diff, encoding="utf-8")
            res = run_audit("--pre-ship", "--diff-file", str(diff_file))
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_print_skipped_in_tests_but_flagged_in_prod_strict(self) -> None:
        diff_test = (
            "diff --git a/tests/test_app.py b/tests/test_app.py\n"
            "+++ b/tests/test_app.py\n"
            '+print("debug output")\n'
        )
        diff_prod = (
            "diff --git a/src/app.py b/src/app.py\n"
            "+++ b/src/app.py\n"
            '+print("debug output")\n'
        )
        with tempfile.TemporaryDirectory() as tmp:
            test_diff = Path(tmp) / "test.diff"
            test_diff.write_text(diff_test, encoding="utf-8")
            res_test = run_audit("--pre-ship", "--diff-file", str(test_diff), "--strict")
            self.assertEqual(res_test.returncode, 0, res_test.stdout + res_test.stderr)

            prod_diff = Path(tmp) / "prod.diff"
            prod_diff.write_text(diff_prod, encoding="utf-8")
            res_warn = run_audit("--pre-ship", "--diff-file", str(prod_diff))
            self.assertEqual(res_warn.returncode, 0, res_warn.stdout + res_warn.stderr)
            self.assertIn("print(", res_warn.stdout + res_warn.stderr)

            res_strict = run_audit("--pre-ship", "--diff-file", str(prod_diff), "--strict")
            self.assertEqual(res_strict.returncode, 1)

    def test_pre_ship_outside_git_repo_fails_gracefully(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            res = run_audit("--pre-ship", cwd=Path(tmp))
            self.assertEqual(res.returncode, 1)
            self.assertIn("git", (res.stdout + res.stderr).lower())


if __name__ == "__main__":
    unittest.main()
