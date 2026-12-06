import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "debug_session.py"


def run_debug(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), *args],
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        check=False,
    )


class TestDebugSession(unittest.TestCase):
    def test_init_creates_structured_session_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session_file = Path(tmp) / ".specra-debug.md"
            res = run_debug("--init", "auth-token-expiry", "--file", str(session_file))
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertTrue(session_file.is_file())
            content = session_file.read_text(encoding="utf-8")
            for heading in (
                "## Bug Slug",
                "## Symptom & Reproduction Command",
                "## Baseline Failure Evidence",
                "## Attempt Log",
                "## Confirmed Root Cause",
                "## Regression Test",
            ):
                self.assertIn(heading, content)
            self.assertIn("auth-token-expiry", content)

    def test_circuit_breaker_triggers_exit_2_on_two_consecutive_fails_and_recovers_on_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session_file = Path(tmp) / ".specra-debug.md"
            run_debug("--init", "cache-race", "--file", str(session_file))

            r1 = run_debug(
                "--log-attempt",
                "--file",
                str(session_file),
                "--hypothesis",
                "Missing lock on cache dict",
                "--result",
                "fail",
                "--evidence",
                "Test still failed with KeyError",
            )
            self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)

            r2 = run_debug(
                "--log-attempt",
                "--file",
                str(session_file),
                "--hypothesis",
                "TTL expired early",
                "--result",
                "fail",
                "--evidence",
                "KeyError persisted",
            )
            self.assertEqual(r2.returncode, 2, r2.stdout + r2.stderr)
            self.assertIn("CIRCUIT BREAKER TRIGGERED", r2.stdout + r2.stderr)

            r3 = run_debug(
                "--log-attempt",
                "--file",
                str(session_file),
                "--hypothesis",
                "Async task mutated key before read",
                "--result",
                "pass",
                "--evidence",
                "5/5 tests passed",
            )
            self.assertEqual(r3.returncode, 0, r3.stdout + r3.stderr)
            content = session_file.read_text(encoding="utf-8")
            self.assertIn("Attempt 1", content)
            self.assertIn("Attempt 2", content)
            self.assertIn("Attempt 3", content)

    def test_verify_close_enforces_complete_evidence_and_passing_latest_attempt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session_file = Path(tmp) / ".specra-debug.md"
            run_debug("--init", "null-pointer", "--file", str(session_file))

            # Fails initially due to TBD placeholders and no passing attempt
            r_incomplete = run_debug("--verify-close", "--file", str(session_file))
            self.assertEqual(r_incomplete.returncode, 1)

            session_file.write_text(
                "# Debug Session\n\n"
                "## Bug Slug\nnull-pointer\n\n"
                "## Symptom & Reproduction Command\n`pytest tests/test_parser.py` failed with AttributeError\n\n"
                "## Baseline Failure Evidence\nAttributeError: 'NoneType' has no attribute 'strip'\n\n"
                "## Attempt Log\n"
                "- **Attempt 1** [2026-12-03 11:00:00 UTC] | **Result:** `pass` | **Hypothesis:** Empty header returns None | **Evidence:** 4/4 tests pass\n\n"
                "## Confirmed Root Cause\n`parse_header()` returned `None` instead of `\"\"` when header was absent.\n\n"
                "## Regression Test\nAdded `test_parse_missing_header_returns_empty_string` in `tests/test_parser.py` (4/4 pass).\n",
                encoding="utf-8",
            )
            r_ok = run_debug("--verify-close", "--file", str(session_file))
            self.assertEqual(r_ok.returncode, 0, r_ok.stdout + r_ok.stderr)

    def test_slug_isolated_state_and_verify_close_auto_archive_and_purge(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            # --init with --bug sanitizes slug and stores under .specra/debug/<slug>.md
            r_init = run_debug("--init", "--bug", "Auth Token Expiry!", cwd=repo)
            self.assertEqual(r_init.returncode, 0, r_init.stdout + r_init.stderr)
            expected_file = repo / ".specra" / "debug" / "auth-token-expiry.md"
            self.assertTrue(expected_file.is_file())

            # Complete evidence and passing attempt
            expected_file.write_text(
                "# Debug Session: auth-token-expiry\n\n"
                "## Bug Slug\nauth-token-expiry\n\n"
                "## Symptom & Reproduction Command\n`pytest tests/test_auth.py` failed\n\n"
                "## Baseline Failure Evidence\nTokenExpiredError\n\n"
                "## Attempt Log\n"
                "- **Attempt 1** [2026-12-06 10:00:00 UTC] | **Result:** `pass` | **Hypothesis:** Clock skew | **Evidence:** 3/3 pass\n\n"
                "## Confirmed Root Cause\nMissing leeway in JWT decode.\n\n"
                "## Regression Test\nAdded `test_clock_skew_leeway` (3/3 pass).\n",
                encoding="utf-8",
            )
            r_close = run_debug("--verify-close", "--bug", "Auth Token Expiry!", cwd=repo)
            self.assertEqual(r_close.returncode, 0, r_close.stdout + r_close.stderr)
            self.assertFalse(expected_file.exists())
            archived = list((repo / ".specra" / "debug" / "archive").glob("*-auth-token-expiry.md"))
            self.assertEqual(len(archived), 1)

            # --purge deletes instead of archiving
            r_init2 = run_debug("--init", cwd=repo)
            self.assertEqual(r_init2.returncode, 0, r_init2.stdout + r_init2.stderr)
            default_file = repo / ".specra" / "debug" / "active-bug.md"
            self.assertTrue(default_file.is_file())
            default_file.write_text(
                expected_file.read_text(encoding="utf-8") if expected_file.exists() else archived[0].read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            r_purge = run_debug("--verify-close", "--purge", cwd=repo)
            self.assertEqual(r_purge.returncode, 0, r_purge.stdout + r_purge.stderr)
            self.assertFalse(default_file.exists())


if __name__ == "__main__":
    unittest.main()
