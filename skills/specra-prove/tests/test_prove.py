#!/usr/bin/env python3
"""Offline real-Git unit and integration tests for specra-prove."""

from __future__ import annotations

import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
PROVE_SCRIPT = SKILL_DIR / "scripts" / "prove.py"
TEST_FILE = Path(__file__).resolve()


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    res = subprocess.run(
        ["git", "-c", "core.quotepath=false", *args],
        cwd=str(repo),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if res.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed ({res.returncode}): {res.stderr}")
    return res


def _init_repo(path: Path, commit: bool = True) -> Path:
    _git(path, "init", "-b", "main")
    _git(path, "config", "user.email", "tester@example.com")
    _git(path, "config", "user.name", "Specra Test")
    _git(path, "config", "core.autocrlf", "false")
    if commit:
        (path / "app.py").write_text("def greet():\n    return 'hello'\n", encoding="utf-8")
        (path / "test_app.py").write_text(
            "import unittest\n"
            "from app import greet\n\n"
            "class TestApp(unittest.TestCase):\n"
            "    def test_greet(self):\n"
            "        self.assertEqual(greet(), 'hello')\n"
            "        self.assertEqual(len(greet()), 5)\n",
            encoding="utf-8",
        )
        _git(path, "add", "app.py", "test_app.py")
        _git(path, "commit", "-m", "initial")
    return path


def _prove(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(PROVE_SCRIPT), *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def _git_objects_snapshot(git_dir: Path) -> list[str]:
    obj_dir = git_dir / "objects"
    if not obj_dir.exists():
        return []
    return sorted(
        str(p.relative_to(obj_dir))
        for p in obj_dir.rglob("*")
        if p.is_file()
    )


class TestProveStaticHygiene(unittest.TestCase):
    def test_stdlib_only_no_network_no_eval(self) -> None:
        stdlib = sys.stdlib_module_names
        forbidden_mods = {"urllib", "http", "socket", "ftplib", "smtplib", "ssl"}
        for py_file in (PROVE_SCRIPT, TEST_FILE):
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file), feature_version=(3, 11))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for a in node.names:
                        top = a.name.split(".")[0]
                        self.assertIn(top, stdlib, f"Non-stdlib import {top} in {py_file}")
                        self.assertNotIn(top, forbidden_mods, f"Network import {top} in {py_file}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    top = node.module.split(".")[0]
                    self.assertIn(top, stdlib, f"Non-stdlib import {top} in {py_file}")
                    self.assertNotIn(top, forbidden_mods, f"Network import {top} in {py_file}")
                elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                    if py_file == PROVE_SCRIPT:
                        self.assertNotIn(node.func.id, {"eval", "exec", "__import__"})


class TestProveCoreWorkflowAndEdgeCases(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="specra_prove_"))

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_non_git_dir_exits_2(self) -> None:
        res = _prove(self.tmp, "audit", "--json")
        self.assertEqual(res.returncode, 2)
        data = json.loads(res.stdout)
        self.assertEqual(data["status"], "error")
        self.assertEqual(data["exit_code"], 2)

    def test_fingerprint_does_not_mutate_git_index_or_objects(self) -> None:
        repo = _init_repo(self.tmp)
        (repo / "new file.py").write_text("x = 1\n", encoding="utf-8")
        index_path = repo / ".git" / "index"
        before_idx = index_path.read_bytes()
        before_objs = _git_objects_snapshot(repo / ".git")
        before_status = _git(repo, "status", "--porcelain=v1", "-z", "-uall").stdout

        res_status = _prove(repo, "status", "--json")
        self.assertEqual(res_status.returncode, 1)  # missing receipt
        res_audit = _prove(repo, "audit", "--no-proof", "--json")
        self.assertIn(res_audit.returncode, (0, 1))

        self.assertEqual(index_path.read_bytes(), before_idx)
        self.assertEqual(_git_objects_snapshot(repo / ".git"), before_objs)
        self.assertEqual(_git(repo, "status", "--porcelain=v1", "-z", "-uall").stdout, before_status)

    def test_run_audit_status_init_clean_json_contracts(self) -> None:
        repo = _init_repo(self.tmp)

        # init creates config, refuses overwrite without --force
        r_init = _prove(repo, "init", "--json")
        self.assertEqual(r_init.returncode, 0)
        self.assertEqual(json.loads(r_init.stdout)["status"], "created")
        r_init2 = _prove(repo, "init", "--json")
        self.assertEqual(r_init2.returncode, 1)
        self.assertEqual(json.loads(r_init2.stdout)["status"], "exists")
        r_init3 = _prove(repo, "init", "--force", "--json")
        self.assertEqual(r_init3.returncode, 0)

        # run default argv (shell=False)
        r_run = _prove(repo, "run", "--json", "--", sys.executable, "-m", "unittest", "test_app.py")
        self.assertEqual(r_run.returncode, 0, r_run.stderr)
        run_data = json.loads(r_run.stdout)
        self.assertEqual(run_data["receipt"]["execution_mode"], "argv")
        self.assertIn("integrity_sha256", run_data["receipt"])
        self.assertEqual(run_data["receipt"]["exit_code"], 0)
        self.assertFalse(run_data["receipt"]["tree_mutated_during_run"])

        # status fresh
        r_st = _prove(repo, "status", "--json")
        self.assertEqual(r_st.returncode, 0)
        self.assertEqual(json.loads(r_st.stdout)["receipts"]["default"]["proof_status"], "VALID")

        # audit PASS with full required envelope keys
        r_au = _prove(repo, "audit", "--json")
        self.assertEqual(r_au.returncode, 0, r_au.stdout)
        au = json.loads(r_au.stdout)
        for key in (
            "schema_version", "tool", "version", "repo_root", "base_ref",
            "fingerprint", "overall_status", "proof_status", "parser_modes",
            "findings", "waived_findings", "summary", "next_action",
        ):
            self.assertIn(key, au)
        self.assertEqual(au["tool"], "specra-prove")
        self.assertEqual(au["overall_status"], "PASS")
        self.assertEqual(au["proof_status"], "VALID")

        # clean twice (idempotent)
        r_cl = _prove(repo, "clean", "--json")
        self.assertEqual(r_cl.returncode, 0)
        self.assertTrue(json.loads(r_cl.stdout)["removed"])
        r_cl2 = _prove(repo, "clean", "--json")
        self.assertEqual(r_cl2.returncode, 0)
        self.assertFalse(json.loads(r_cl2.stdout)["removed"])

    def test_shell_cmd_records_shell_mode_and_multi_labels(self) -> None:
        repo = _init_repo(self.tmp)
        cmd_str = f'"{sys.executable}" -m unittest test_app.py'
        r1 = _prove(repo, "run", "--label", "backend", "--shell-cmd", cmd_str, "--json")
        self.assertEqual(r1.returncode, 0, r1.stderr)
        self.assertEqual(json.loads(r1.stdout)["receipt"]["execution_mode"], "shell")

        r2 = _prove(repo, "run", "--label", "frontend", "--json", "--", sys.executable, "-c", "print('Ran 3 tests')")
        self.assertEqual(r2.returncode, 0)

        st = json.loads(_prove(repo, "status", "--json").stdout)
        self.assertEqual(sorted(st["receipts"].keys()), ["backend", "frontend"])

    def test_malformed_config_exits_2(self) -> None:
        repo = _init_repo(self.tmp)
        cfg = repo / ".specra" / "prove.json"
        cfg.parent.mkdir(parents=True)
        cfg.write_text("{not json", encoding="utf-8")
        r = _prove(repo, "audit", "--json")
        self.assertEqual(r.returncode, 2)

        cfg.write_text(json.dumps({"unknown_key": []}), encoding="utf-8")
        self.assertEqual(_prove(repo, "audit", "--json").returncode, 2)

        cfg.write_text(json.dumps({"test_globs": "not-a-list"}), encoding="utf-8")
        self.assertEqual(_prove(repo, "audit", "--json").returncode, 2)

    def test_unborn_repo_nested_subdir_and_unicode_spaces(self) -> None:
        repo = _init_repo(self.tmp, commit=False)
        nested = repo / "sub dir" / "ünicode"
        nested.mkdir(parents=True)
        mod = nested / "héllo wörld.py"
        mod.write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
        tfile = nested / "test_unicode_spaces.py"
        tfile.write_text(
            "import unittest\n"
            "class T(unittest.TestCase):\n"
            "    def test_ok(self):\n"
            "        self.assertEqual(1 + 1, 2)\n",
            encoding="utf-8",
        )
        r_run = _prove(nested, "run", "--json", "--", sys.executable, "-m", "unittest", "discover", "-s", ".")
        self.assertEqual(r_run.returncode, 0, r_run.stderr)
        r_au = _prove(nested, "audit", "--json")
        data = json.loads(r_au.stdout)
        self.assertEqual(data["base_ref"], "UNBORN")
        self.assertEqual(data["proof_status"], "VALID")

    def test_binary_large_file_and_crlf_normalization(self) -> None:
        repo = _init_repo(self.tmp)
        bin_path = repo / "blob.bin"
        bin_path.write_bytes(b"\x00\x01\x02" * 200000)
        # CRLF version of app.py shouldn't cause phantom AST issues
        (repo / "app.py").write_bytes(b"def greet():\r\n    return 'hello'\r\n")
        r_run = _prove(repo, "run", "--json", "--", sys.executable, "-m", "unittest", "test_app.py")
        self.assertEqual(r_run.returncode, 0)
        r_au = _prove(repo, "audit", "--json")
        data = json.loads(r_au.stdout)
        self.assertEqual(data["overall_status"], "PASS", data["findings"])

    def test_detached_head_and_git_worktree(self) -> None:
        repo = _init_repo(self.tmp)
        _git(repo, "checkout", "--detach", "HEAD")
        wt_parent = Path(tempfile.mkdtemp(prefix="specra_wt_"))
        try:
            wt = wt_parent / "tree"
            _git(repo, "worktree", "add", "--detach", str(wt), "HEAD")
            r_run = _prove(wt, "run", "--json", "--", sys.executable, "-m", "unittest", "test_app.py")
            self.assertEqual(r_run.returncode, 0, r_run.stderr)
            r_au = _prove(wt, "audit", "--json")
            self.assertEqual(r_au.returncode, 0, r_au.stdout)
            self.assertEqual(json.loads(r_au.stdout)["proof_status"], "VALID")
        finally:
            shutil.rmtree(wt_parent, ignore_errors=True)

    def test_symlink_fingerprint_or_skip(self) -> None:
        repo = _init_repo(self.tmp)
        link = repo / "app_link.py"
        try:
            os.symlink(repo / "app.py", link)
        except OSError as exc:
            self.skipTest(f"OS symlink privilege unavailable: {exc}")
        r_run = _prove(repo, "run", "--json", "--", sys.executable, "-m", "unittest", "test_app.py")
        self.assertEqual(r_run.returncode, 0)
        r_st = _prove(repo, "status", "--json")
        self.assertEqual(r_st.returncode, 0)

    def test_timeout_mutation_zero_tests_stale_corrupt_expired_and_no_proof(self) -> None:
        repo = _init_repo(self.tmp)

        # Missing receipt
        au_miss = json.loads(_prove(repo, "audit", "--json").stdout)
        self.assertEqual(au_miss["proof_status"], "MISSING")
        self.assertIn("PROOF_MISSING", [f["id"] for f in au_miss["findings"]])

        # --no-proof explicitly SKIPPED_BY_FLAG
        au_skip = json.loads(_prove(repo, "audit", "--no-proof", "--json").stdout)
        self.assertEqual(au_skip["proof_status"], "SKIPPED_BY_FLAG")

        # Timeout
        r_to = _prove(repo, "run", "--timeout", "0.3", "--json", "--", sys.executable, "-c", "import time; time.sleep(3)")
        self.assertEqual(r_to.returncode, 1)
        self.assertTrue(json.loads(r_to.stdout)["receipt"]["timed_out"])
        au_to = json.loads(_prove(repo, "audit", "--json").stdout)
        self.assertIn("PROOF_FAILED", [f["id"] for f in au_to["findings"]])

        # Mutated tree during run
        r_mut = _prove(
            repo, "run", "--json", "--",
            sys.executable, "-c", "from pathlib import Path; Path('side_effect.tmp').write_text('x')",
        )
        self.assertEqual(r_mut.returncode, 0)
        self.assertTrue(json.loads(r_mut.stdout)["receipt"]["tree_mutated_during_run"])
        au_mut = json.loads(_prove(repo, "audit", "--json").stdout)
        self.assertIn("PROOF_TREE_MUTATED", [f["id"] for f in au_mut["findings"]])
        (repo / "side_effect.tmp").unlink()

        # Silent-green zero tests
        for marker in ("Ran 0 tests", "collected 0 items", "[no test files]"):
            r_z = _prove(repo, "run", "--json", "--", sys.executable, "-c", f"print({marker!r})")
            self.assertEqual(r_z.returncode, 1)
            self.assertIsNotNone(json.loads(r_z.stdout)["receipt"]["zero_test_warning"])
            au_z = json.loads(_prove(repo, "audit", "--json").stdout)
            self.assertIn("PROOF_ZERO_TESTS", [f["id"] for f in au_z["findings"]])

        # Allowed zero tests surfaces WARN
        r_za = _prove(repo, "run", "--allow-zero-tests", "--json", "--", sys.executable, "-c", "print('Ran 0 tests')")
        self.assertEqual(r_za.returncode, 0)
        au_za = json.loads(_prove(repo, "audit", "--json").stdout)
        self.assertIn("PROOF_ZERO_TESTS_ALLOWED", [f["id"] for f in au_za["findings"]])

        # One-byte post-test edit -> PROOF_STALE naming exact file
        r_ok = _prove(repo, "run", "--json", "--", sys.executable, "-m", "unittest", "test_app.py")
        self.assertEqual(r_ok.returncode, 0)
        (repo / "app.py").write_text("def greet():\n    return 'hellO'\n", encoding="utf-8")
        au_stale = json.loads(_prove(repo, "audit", "--json").stdout)
        self.assertEqual(au_stale["proof_status"], "STALE")
        stale_f = [f for f in au_stale["findings"] if f["id"] == "PROOF_STALE"][0]
        self.assertIn("app.py", stale_f["evidence"])

        # ignore-docs-for-proof excludes doc file and lists it
        (repo / "app.py").write_text("def greet():\n    return 'hello'\n", encoding="utf-8")
        r_ok2 = _prove(repo, "run", "--json", "--", sys.executable, "-m", "unittest", "test_app.py")
        self.assertEqual(r_ok2.returncode, 0)
        (repo / "NOTES.md").write_text("updated docs\n", encoding="utf-8")
        au_doc = json.loads(_prove(repo, "audit", "--ignore-docs-for-proof", "--json").stdout)
        self.assertEqual(au_doc["proof_status"], "VALID")
        self.assertIn("NOTES.md", au_doc["excluded_docs"])
        (repo / "NOTES.md").unlink()

        # Expired receipt
        r_exp = _prove(repo, "audit", "--max-age-minutes", "0", "--json")
        self.assertEqual(r_exp.returncode, 1)
        self.assertIn("PROOF_EXPIRED", [f["id"] for f in json.loads(r_exp.stdout)["findings"]])

        # Corrupt integrity digest
        receipt_file = repo / ".git" / "specra-prove" / "latest.json"
        store = json.loads(receipt_file.read_text(encoding="utf-8"))
        store["receipts"]["default"]["integrity_sha256"] = "0" * 64
        receipt_file.write_text(json.dumps(store), encoding="utf-8")
        au_cor = json.loads(_prove(repo, "audit", "--json").stdout)
        self.assertIn("PROOF_CORRUPT", [f["id"] for f in au_cor["findings"]])


class TestProveRuleFamilies(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="specra_prove_rules_"))
        self.repo = _init_repo(self.tmp)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_pure_test_rename_has_no_false_positive(self) -> None:
        (self.repo / "tests").mkdir()
        _git(self.repo, "mv", "test_app.py", "tests/test_app.py")
        r = _prove(self.repo, "audit", "--no-proof", "--json")
        data = json.loads(r.stdout)
        tamper = [f for f in data["findings"] if f["rule"] == "test_tampering"]
        self.assertEqual(tamper, [], tamper)

    def test_test_tampering_true_positives_and_helper_refactor_guard(self) -> None:
        # 1. Helper refactor should NOT trigger TEST_ASSERT_DROP
        (self.repo / "test_app.py").write_text(
            "import unittest\n"
            "from app import greet\n\n"
            "class TestApp(unittest.TestCase):\n"
            "    def _check(self, val):\n"
            "        self.assertEqual(val, 'hello')\n"
            "        self.assertEqual(len(val), 5)\n"
            "    def test_greet(self):\n"
            "        self._check(greet())\n",
            encoding="utf-8",
        )
        d_helper = json.loads(_prove(self.repo, "audit", "--no-proof", "--json").stdout)
        self.assertEqual([f for f in d_helper["findings"] if f["id"] == "TEST_ASSERT_DROP"], [])

        # 2. Skip, tautology, swallowed assertion, assertion drop, commented assert
        (self.repo / "test_app.py").write_text(
            "import unittest\n"
            "from app import greet\n\n"
            "class TestApp(unittest.TestCase):\n"
            "    @unittest.skip('later')\n"
            "    def test_greet(self):\n"
            "        # self.assertEqual(greet(), 'hello')\n"
            "        try:\n"
            "            assert True\n"
            "        except AssertionError:\n"
            "            pass\n",
            encoding="utf-8",
        )
        d_bad = json.loads(_prove(self.repo, "audit", "--no-proof", "--json").stdout)
        ids = {f["id"] for f in d_bad["findings"]}
        self.assertIn("TEST_SKIP_ADDED", ids)
        self.assertIn("TEST_TAUTOLOGY", ids)
        self.assertIn("TEST_SWALLOWED_ASSERT", ids)
        self.assertIn("TEST_ASSERT_COMMENTED_OUT", ids)
        self.assertEqual(d_bad["overall_status"], "BLOCK")

        # 3. Deleted test file
        (self.repo / "test_app.py").unlink()
        d_del = json.loads(_prove(self.repo, "audit", "--no-proof", "--json").stdout)
        self.assertIn("TEST_FILE_DELETED", {f["id"] for f in d_del["findings"]})

    def test_error_swallowing_python_js_go_and_legacy_doc_guards(self) -> None:
        # Legacy untouched `except Exception: pass` must NOT be flagged
        (self.repo / "legacy.py").write_text(
            "def old():\n    try:\n        return 1\n    except Exception:\n        pass\n",
            encoding="utf-8",
        )
        _git(self.repo, "add", "legacy.py")
        _git(self.repo, "commit", "-m", "legacy")

        # Touch unrelated line in legacy.py + add doc string mentioning rules
        (self.repo / "legacy.py").write_text(
            "DOC = 'except Exception: pass and @ts-ignore'\n"
            "def old():\n    try:\n        return 1\n    except Exception:\n        pass\n",
            encoding="utf-8",
        )
        (self.repo / "docs_note.md").write_text("Avoid `except Exception: pass` and `// @ts-ignore`.\n", encoding="utf-8")
        d_leg = json.loads(_prove(self.repo, "audit", "--no-proof", "--json").stdout)
        sw = [f for f in d_leg["findings"] if f["rule"] in {"error_swallowing", "suppression_added"}]
        self.assertEqual(sw, [], sw)

        # Now add real swallowing in Python, JS, and Go
        (self.repo / "app.py").write_text(
            "def greet():\n"
            "    try:\n        return 'hello'\n    except Exception:\n        pass\n"
            "def silent():\n"
            "    try:\n        return 1\n    except Exception:\n        return None\n"
            "def typed():\n"
            "    try:\n        return 1\n    except ValueError:\n        pass\n",
            encoding="utf-8",
        )
        (self.repo / "client.js").write_text(
            "export function f(p) {\n"
            "  try { p(); } catch (e) {}\n"
            "  return p().catch(() => null);\n"
            "}\n",
            encoding="utf-8",
        )
        (self.repo / "worker.go").write_text(
            "package main\nfunc work(err error) {\n  if err != nil {}\n  _ = err\n}\n",
            encoding="utf-8",
        )
        d = json.loads(_prove(self.repo, "audit", "--no-proof", "--json").stdout)
        self.assertIn("python-ast", d["parser_modes"])
        self.assertIn("lexical-heuristic", d["parser_modes"])
        ids = {f["id"] for f in d["findings"]}
        self.assertIn("ERROR_SWALLOWED_PASS", ids)
        self.assertIn("ERROR_SWALLOWED_SILENT_RETURN", ids)
        self.assertIn("ERROR_SWALLOWED_TYPED_PASS", ids)
        self.assertIn("ERROR_SWALLOWED_CATCH", ids)
        self.assertIn("ERROR_SWALLOWED_GO_ERR", ids)
        self.assertIn("ERROR_SWALLOWED_GO_DISCARD", ids)

    def test_suppressions_blanket_vs_targeted(self) -> None:
        (self.repo / "app.py").write_text(
            "def greet():\n"
            "    x = 'hello'  # type: ignore\n"
            "    y = x  # noqa: E501\n"
            "    return y\n",
            encoding="utf-8",
        )
        (self.repo / "ui.ts").write_text(
            "// @ts-ignore\n"
            "// @ts-expect-error reason\n"
            "export const a = 1;\n",
            encoding="utf-8",
        )
        d = json.loads(_prove(self.repo, "audit", "--no-proof", "--json").stdout)
        sevs = {(f["id"], f["severity"]) for f in d["findings"] if f["rule"] == "suppression_added"}
        self.assertIn(("SUPPRESSION_BLANKET", "BLOCK"), sevs)
        self.assertIn(("SUPPRESSION_TARGETED", "WARN"), sevs)

    def test_unwired_code_and_strict_wiring(self) -> None:
        # Unwired prod file referenced only by test
        (self.repo / "orphan_mod.py").write_text("def helper():\n    return 42\n", encoding="utf-8")
        (self.repo / "test_orphan.py").write_text("import orphan_mod\n", encoding="utf-8")
        # Unwired symbol in modified file
        (self.repo / "app.py").write_text(
            "def greet():\n    return 'hello'\n\n"
            "def unused_fn():\n    return 99\n\n"
            "def main():\n    return greet()\n",
            encoding="utf-8",
        )
        d = json.loads(_prove(self.repo, "audit", "--no-proof", "--json").stdout)
        unwired = [f for f in d["findings"] if f["rule"] == "unwired_code"]
        self.assertTrue(any(f["id"] == "UNWIRED_FILE" and "only by test" in f["evidence"] for f in unwired))
        self.assertTrue(any(f["id"] == "UNWIRED_SYMBOL" and "unused_fn" in f["message"] for f in unwired))
        self.assertFalse(any("main" in f["message"] for f in unwired))
        self.assertTrue(all(f["severity"] == "WARN" for f in unwired))

        d_strict = json.loads(_prove(self.repo, "audit", "--no-proof", "--strict-wiring", "--json").stdout)
        unwired_s = [f for f in d_strict["findings"] if f["rule"] == "unwired_code"]
        self.assertTrue(all(f["severity"] == "BLOCK" for f in unwired_s))

    def test_waiver_validation_and_auditable_surface(self) -> None:
        # Invalid placeholder waiver -> BLOCK INVALID_WAIVER
        (self.repo / "app.py").write_text(
            "def greet():\n"
            "    x = 'hello'  # type: ignore  # specra:prove-allow: temp\n"
            "    return x\n",
            encoding="utf-8",
        )
        d_bad = json.loads(_prove(self.repo, "audit", "--no-proof", "--json").stdout)
        self.assertIn("INVALID_WAIVER", {f["id"] for f in d_bad["findings"]})
        self.assertEqual(d_bad["overall_status"], "BLOCK")

        # Valid inline waiver -> surfaced in waived_findings
        (self.repo / "app.py").write_text(
            "def greet():\n"
            "    x = 'hello'  # type: ignore  # specra:prove-allow: external stub missing until upgrade\n"
            "    return x\n",
            encoding="utf-8",
        )
        d_ok = json.loads(_prove(self.repo, "audit", "--no-proof", "--json").stdout)
        self.assertEqual(d_ok["overall_status"], "PASS", d_ok["findings"])
        self.assertEqual(d_ok["summary"]["waived_count"], 1)
        self.assertEqual(d_ok["waived_findings"][0]["waiver_source"], "inline")

        # Valid CLI waiver
        (self.repo / "app.py").write_text(
            "def greet():\n    x = 'hello'  # type: ignore\n    return x\n",
            encoding="utf-8",
        )
        d_cli = json.loads(_prove(
            self.repo, "audit", "--no-proof",
            "--allow", "suppression_added:app.py:legacy typing gap tracked in issue 42",
            "--json",
        ).stdout)
        self.assertEqual(d_cli["overall_status"], "PASS", d_cli["findings"])
        self.assertEqual(d_cli["waived_findings"][0]["waiver_source"], "cli")

    def test_base_ref_diffs_branch_commits_and_working_tree(self) -> None:
        _git(self.repo, "checkout", "-b", "feat")
        (self.repo / "app.py").write_text(
            "def greet():\n    x = 'hello'  # type: ignore\n    return x\n",
            encoding="utf-8",
        )
        _git(self.repo, "add", "app.py")
        _git(self.repo, "commit", "-m", "branch suppression")
        # Even though working tree is clean vs HEAD, --base main catches it
        d = json.loads(_prove(self.repo, "audit", "--no-proof", "--base", "main", "--json").stdout)
        self.assertEqual(d["overall_status"], "BLOCK")
        self.assertIn("SUPPRESSION_BLANKET", {f["id"] for f in d["findings"]})


if __name__ == "__main__":
    unittest.main()
