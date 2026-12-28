#!/usr/bin/env python3
"""Specra-Prove: deterministic, offline verification and quality-honesty guardrail."""

from __future__ import annotations

import argparse
import ast
import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

TOOL_NAME = "specra-prove"
TOOL_VERSION = "1.0.0"
SCHEMA_VERSION = "1.0"
RECEIPT_DIR_NAME = "specra-prove"
RECEIPT_FILE_NAME = "latest.json"
CONFIG_REL_PATH = Path(".specra") / "prove.json"
MAX_TAIL_BYTES = 4096
HASH_CHUNK_BYTES = 65536
BINARY_SNIFF_BYTES = 8192
MAX_SCAN_FILE_BYTES = 2 * 1024 * 1024

EXIT_OK = 0
EXIT_FAIL = 1
EXIT_ERROR = 2

CODE_EXTENSIONS = {
    ".py", ".pyi", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs",
    ".go", ".rs", ".java", ".kt", ".kts", ".cs",
}
PYTHON_EXTENSIONS = {".py"}
JS_TS_EXTENSIONS = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"}
DOC_EXTENSIONS = {".md", ".rst", ".txt"}
EXCLUDED_CODE_EXTENSIONS = {
    ".md", ".rst", ".txt", ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg",
    ".lock", ".snap", ".svg", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico",
    ".pdf", ".zip", ".gz", ".tar", ".wasm", ".map", ".min.js", ".min.css",
}
SCAN_SKIP_DIRS = {
    ".git", "node_modules", ".venv", "venv", "dist", "build",
    "__pycache__", ".next", ".specra", ".mypy_cache", ".pytest_cache",
}
DEFAULT_ENTRYPOINT_NAMES = {
    "__init__.py", "__main__.py", "setup.py", "conftest.py",
}
DEFAULT_ENTRYPOINT_STEMS = {"main", "index", "app", "cli"}
ALLOWED_CONFIG_KEYS = {
    "test_globs", "ignore_globs", "doc_globs", "entrypoint_globs", "labels",
}
DEFAULT_CONFIG: dict[str, Any] = {
    "test_globs": [],
    "ignore_globs": [],
    "doc_globs": [],
    "entrypoint_globs": [],
    "labels": {},
}

ZERO_TEST_PATTERNS = (
    re.compile(r"\bRan 0 tests\b", re.IGNORECASE),
    re.compile(r"\bcollected 0 items\b", re.IGNORECASE),
    re.compile(r"\bno tests ran\b", re.IGNORECASE),
    re.compile(r"\b0 passed,\s*0 failed\b", re.IGNORECASE),
    re.compile(r"\b0 passing\b", re.IGNORECASE),
    re.compile(r"\[no test files\]", re.IGNORECASE),
    re.compile(r"\bno test specified\b", re.IGNORECASE),
    re.compile(r"\bNo tests found\b", re.IGNORECASE),
)

PLACEHOLDER_WAIVER_REASONS = {
    "todo", "fixme", "tbd", "temp", "temporary", "later", "skip", "ignore",
    "because", "ok", "needed", "wip", "xxx", "test",
}
WAIVER_INLINE_RE = re.compile(
    r"(?:#|//|/\*)\s*specra:prove-allow\s*:\s*(.*?)(?:\*/|$)", re.IGNORECASE
)

SKIP_MARKER_PATTERNS = (
    ("unittest skip", re.compile(r"@unittest\.skip(?:If|Unless)?\b")),
    ("unittest expectedFailure", re.compile(r"@unittest\.expectedFailure\b")),
    ("self.skipTest", re.compile(r"\bself\.skipTest\s*\(")),
    ("pytest skip/xfail", re.compile(r"@pytest\.mark\.(?:skip|skipif|xfail)\b")),
    ("pytest.skip/xfail", re.compile(r"\bpytest\.(?:skip|xfail)\s*\(")),
    ("Go t.Skip", re.compile(r"\bt\.Skip(?:f|Now)?\s*\(")),
    ("JS skip/only", re.compile(r"\b(?:it|test|describe)\.(?:skip|only)\s*\(")),
    ("JS xit/xtest/xdescribe/fit/fdescribe", re.compile(r"\b(?:xit|xtest|xdescribe|fit|fdescribe)\s*\(")),
    ("Rust ignore", re.compile(r"#\[ignore\b")),
    ("Java/Kotlin Disabled/Ignore", re.compile(r"@(?:Disabled|Ignore)\b")),
    ("skip: true", re.compile(r"\bskip\s*:\s*true\b")),
)

TAUTOLOGY_LEX_PATTERNS = (
    re.compile(r"\bexpect\s*\(\s*true\s*\)\s*\.toBe\s*\(\s*true\s*\)"),
    re.compile(r"\bexpect\s*\(\s*false\s*\)\s*\.toBe\s*\(\s*false\s*\)"),
    re.compile(r"\bexpect\s*\(\s*1\s*\)\s*\.toBe\s*\(\s*1\s*\)"),
)

COMMENTED_ASSERT_RE = re.compile(
    r"^\s*(?:#|//)\s*(?:assert\b|self\.assert\w*\s*\(|expect\s*\(|assertEquals\s*\(|require\.\w+\s*\(|t\.(?:Fatal|Error)\w*\s*\()"
)

STRICT_ASSERT_NAMES = {
    "assertEqual", "assertEquals", "assertDictEqual", "assertListEqual",
    "assertSetEqual", "assertTupleEqual", "assertSequenceEqual",
    "assertMultiLineEqual", "assertCountEqual", "assertAlmostEqual",
    "assertIs", "assertRaises", "assertRaisesRegex", "assertRegex",
}
LOOSE_ASSERT_NAMES = {"assertIsNotNone", "assertTrue", "assertFalse", "assertIn"}
IGNORED_DECORATOR_PREFIXES = (
    "app.", "router.", "cli.", "click.", "pytest.", "property",
    "override", "abstractmethod", "staticmethod", "classmethod",
    "functools.lru_cache", "lru_cache", "dataclass",
)
SEVERITY_ORDER = {"BLOCK": 3, "WARN": 2, "INFO": 1}

BLANKET_SUPPRESSION_PATTERNS = (
    ("bare # type: ignore", re.compile(r"#\s*type:\s*ignore\b(?!\s*\[)")),
    ("bare # noqa", re.compile(r"#\s*noqa\b(?!\s*:)")),
    ("# pylint: disable=all", re.compile(r"#\s*pylint:\s*disable\s*=\s*all\b")),
    ("// @ts-nocheck", re.compile(r"//\s*@ts-nocheck\b")),
    ("// @ts-ignore", re.compile(r"//\s*@ts-ignore\b")),
    ("/* eslint-disable */", re.compile(r"/\*\s*eslint-disable\s*\*/")),
    ("bare // nolint", re.compile(r"//\s*nolint\b(?!\s*:)")),
    ("# pragma: no cover", re.compile(r"#\s*pragma:\s*no\s+cover\b")),
)
TARGETED_SUPPRESSION_PATTERNS = (
    ("# type: ignore[code]", re.compile(r"#\s*type:\s*ignore\s*\[[^\]]+\]")),
    ("# noqa: code", re.compile(r"#\s*noqa\s*:\s*[A-Za-z0-9_,\s-]+")),
    ("// @ts-expect-error", re.compile(r"//\s*@ts-expect-error\b")),
    ("// eslint-disable-next-line", re.compile(r"//\s*eslint-disable-next-line\s+\S+")),
    ("// nolint:linter", re.compile(r"//\s*nolint\s*:\s*[A-Za-z0-9_,-]+")),
    ("#[allow(...)]", re.compile(r"#\[allow\s*\([^)]+\)\]")),
    ("@SuppressWarnings(...)", re.compile(r"@SuppressWarnings\s*\(")),
    ("# nosec", re.compile(r"#\s*nosec\b")),
)

LEX_TEST_DECL_RE = re.compile(
    r"(?:^\s*(?:it|test)\s*\(|\bfunc\s+Test\w*\s*\(|@Test\b)", re.MULTILINE
)
LEX_ASSERT_RE = re.compile(
    r"(?:\bexpect\s*\(|\bassert(?:Equals|True|False|NotNull|Null|That)?\s*\(|\bt\.(?:Fatal|Fatalf|Error|Errorf)\s*\(|\brequire\.\w+\s*\()"
)
LEX_STRICT_JS_RE = re.compile(r"\.(?:toBe|toEqual|toStrictEqual)\s*\(")
LEX_LOOSE_JS_RE = re.compile(r"\.(?:toBeDefined|toBeTruthy|toBeFalsy)\s*\(")
JS_EMPTY_CATCH_RE = re.compile(r"\bcatch(?:\s*\([^)]*\))?\s*\{\s*\}")
JS_EMPTY_DOT_CATCH_RE = re.compile(r"\.catch\s*\(\s*(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>\s*(?:\{\s*\}|null|undefined)\s*\)")
JS_DOT_CATCH_EMPTY_BODY_RE = re.compile(r"\.catch\s*\(\s*(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>\s*\{\s*\}\s*\)")
JS_COMMENT_ONLY_CATCH_RE = re.compile(r"\bcatch(?:\s*\([^)]*\))?\s*\{\s*(?://[^\n]*|/\*[\s\S]*?\*/)\s*\}")
GO_EMPTY_ERR_RE = re.compile(r"\bif\s+err\s*!=\s*nil\s*\{\s*\}")
GO_DISCARD_ERR_RE = re.compile(r"(?m)^\s*_\s*=\s*err\s*$")


class ProveError(Exception):
    """Operational, CLI, config, or Git error mapped to exit code 2."""


@dataclass
class RepoContext:
    repo_root: Path
    git_dir: Path
    head: str  # SHA or "UNBORN"
    cwd: Path


@dataclass
class Finding:
    id: str
    rule: str
    severity: str  # BLOCK | WARN | INFO
    confidence: str  # high | medium
    file: str
    line: int
    message: str
    evidence: str
    remediation: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "rule": self.rule,
            "severity": self.severity,
            "confidence": self.confidence,
            "file": self.file,
            "line": self.line,
            "message": self.message,
            "evidence": self.evidence,
            "remediation": self.remediation,
        }


@dataclass
class DiffFile:
    status: str  # A, M, D, R, C, U (untracked)
    old_path: str | None
    new_path: str
    is_binary: bool = False
    added_lines: list[tuple[int, str]] = field(default_factory=list)
    removed_lines: list[tuple[int, str]] = field(default_factory=list)
    old_text: str | None = None
    new_text: str | None = None


@dataclass
class WaiverSpec:
    rule: str
    pattern: str
    reason: str
    source: str  # "cli" | "inline"
    file: str = ""
    line: int = 0


def configure_stdio() -> None:
    """Safely request UTF-8 stdio on Windows consoles without failing on pipes."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (OSError, ValueError):
                pass


def normalize_posix(path_str: str) -> str:
    """Normalize any path string to forward slashes without leading './'."""
    cleaned = path_str.strip().replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    return cleaned


def normalize_newlines(text: str) -> str:
    """Normalize CRLF/CR to LF so line endings never trigger phantom edits."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def canonical_json(data: Any) -> str:
    """Serialize data deterministically for SHA-256 digests."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()


def sha256_file_stream(path: Path) -> str:
    """Compute SHA-256 digest of a regular file using bounded chunked reads."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(HASH_CHUNK_BYTES)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def is_binary_bytes(sample: bytes) -> bool:
    return b"\x00" in sample[:BINARY_SNIFF_BYTES]


def is_binary_file(path: Path) -> bool:
    try:
        with path.open("rb") as fh:
            return is_binary_bytes(fh.read(BINARY_SNIFF_BYTES))
    except OSError:
        return False


def read_text_utf8(path: Path) -> str:
    return normalize_newlines(path.read_text(encoding="utf-8", errors="replace"))


def run_git_bytes(args: list[str], cwd: Path) -> subprocess.CompletedProcess[bytes]:
    cmd = ["git", "-c", "core.quotepath=false", *args]
    try:
        return subprocess.run(cmd, cwd=str(cwd), capture_output=True, check=False)
    except OSError as exc:
        raise ProveError(f"Failed to execute git: {exc}") from exc


def run_git_text(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    proc = run_git_bytes(args, cwd)
    return subprocess.CompletedProcess(
        args=proc.args,
        returncode=proc.returncode,
        stdout=proc.stdout.decode("utf-8", errors="replace"),
        stderr=proc.stderr.decode("utf-8", errors="replace"),
    )


def resolve_repo_context(cwd: Path | None = None) -> RepoContext:
    """Resolve repo_root, git_dir (worktree-safe), and HEAD (or UNBORN)."""
    start = (cwd or Path.cwd()).resolve()
    top = run_git_text(["rev-parse", "--show-toplevel"], start)
    if top.returncode != 0 or not top.stdout.strip():
        raise ProveError(f"Not inside a Git repository: {start}")
    repo_root = Path(top.stdout.strip()).resolve()

    gdir = run_git_text(["rev-parse", "--git-dir"], start)
    if gdir.returncode != 0 or not gdir.stdout.strip():
        raise ProveError("Unable to resolve git directory.")
    raw_git_dir = Path(gdir.stdout.strip())
    git_dir = raw_git_dir.resolve() if raw_git_dir.is_absolute() else (start / raw_git_dir).resolve()

    head_res = run_git_text(["rev-parse", "--verify", "HEAD"], repo_root)
    head = head_res.stdout.strip() if head_res.returncode == 0 and head_res.stdout.strip() else "UNBORN"
    return RepoContext(repo_root=repo_root, git_dir=git_dir, head=head, cwd=start)


def load_config(repo_root: Path) -> dict[str, Any]:
    """Load and strictly validate optional .specra/prove.json."""
    cfg_path = repo_root / CONFIG_REL_PATH
    if not cfg_path.exists():
        return dict(DEFAULT_CONFIG)
    try:
        raw = json.loads(cfg_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ProveError(f"Invalid config at '{CONFIG_REL_PATH.as_posix()}': {exc}") from exc
    if not isinstance(raw, dict):
        raise ProveError(f"Config '{CONFIG_REL_PATH.as_posix()}' must be a JSON object.")
    unknown = sorted(set(raw.keys()) - ALLOWED_CONFIG_KEYS)
    if unknown:
        raise ProveError(f"Unknown config key(s) in '{CONFIG_REL_PATH.as_posix()}': {', '.join(unknown)}")

    cfg: dict[str, Any] = {}
    for key in ("test_globs", "ignore_globs", "doc_globs", "entrypoint_globs"):
        val = raw.get(key, [])
        if not isinstance(val, list) or not all(isinstance(x, str) for x in val):
            raise ProveError(f"Config key '{key}' must be a list of strings.")
        cfg[key] = [normalize_posix(x) for x in val]

    labels = raw.get("labels", {})
    if not isinstance(labels, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in labels.items()
    ):
        raise ProveError("Config key 'labels' must be an object mapping label names to command strings.")
    cfg["labels"] = dict(labels)
    return cfg


def match_any_glob(rel_path: str, patterns: list[str]) -> bool:
    norm = normalize_posix(rel_path)
    for pat in patterns:
        p = normalize_posix(pat)
        if p.endswith("/"):
            if norm.startswith(p):
                return True
        elif fnmatch.fnmatch(norm, p):
            return True
    return False


def is_doc_file(rel_path: str, config: dict[str, Any] | None = None) -> bool:
    norm = normalize_posix(rel_path)
    if config and match_any_glob(norm, config.get("doc_globs", [])):
        return True
    return Path(norm).suffix.lower() in DOC_EXTENSIONS


def is_test_file(rel_path: str, config: dict[str, Any] | None = None) -> bool:
    norm = normalize_posix(rel_path)
    if config and match_any_glob(norm, config.get("test_globs", [])):
        return True
    parts = norm.split("/")
    dirs = [d.lower() for d in parts[:-1]]
    name = parts[-1]
    if any(d in {"tests", "test", "__tests__", "spec"} for d in dirs):
        return True
    low = name.lower()
    if re.match(r"^test_.*\.py$", low) or re.match(r".*_test\.py$", low):
        return True
    if re.match(r".*\.(?:test|spec)\.[a-z0-9]+$", low):
        return True
    if low.endswith("_test.go"):
        return True
    if re.match(r".*Test\.(?:java|kt|kts)$", name):
        return True
    if re.match(r".*Tests\.cs$", name):
        return True
    return False


def is_code_file(rel_path: str) -> bool:
    norm = normalize_posix(rel_path)
    low = norm.lower()
    if low.endswith((".min.js", ".min.css")):
        return False
    suffix = Path(norm).suffix.lower()
    if suffix in EXCLUDED_CODE_EXTENSIONS:
        return False
    return suffix in CODE_EXTENSIONS


def is_entrypoint_file(rel_path: str, text: str | None, config: dict[str, Any]) -> bool:
    norm = normalize_posix(rel_path)
    if match_any_glob(norm, config.get("entrypoint_globs", [])):
        return True
    p = Path(norm)
    if p.name in DEFAULT_ENTRYPOINT_NAMES or p.stem.lower() in DEFAULT_ENTRYPOINT_STEMS:
        return True
    lower_parts = [part.lower() for part in p.parts]
    if any(part in {"migrations", "templates"} for part in lower_parts):
        return True
    if text:
        first_line = text.splitlines()[0] if text.splitlines() else ""
        if first_line.startswith("#!") and ("python" in first_line or "node" in first_line or "env" in first_line):
            return True
        if p.suffix == ".py" and re.search(r"""if\s+__name__\s*==\s*['"]__main__['"]\s*:""", text):
            return True
    return False


# ---------------------------------------------------------------------------
# Side-Effect-Free Working-Tree Fingerprint Engine
# ---------------------------------------------------------------------------

def _parse_porcelain_z(raw: bytes) -> list[tuple[str, str]]:
    """Parse `git status --porcelain=v1 -z -uall` into sorted unique (xy, path) entries."""
    seen: dict[str, str] = {}
    tokens = raw.split(b"\x00")
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        i += 1
        if not tok:
            continue
        entry = tok.decode("utf-8", errors="replace")
        if len(entry) < 4:
            continue
        xy = entry[:2]
        path = normalize_posix(entry[3:])
        if path:
            seen[path] = xy
        if ("R" in xy or "C" in xy) and i < len(tokens):
            orig = tokens[i].decode("utf-8", errors="replace")
            i += 1
            orig_norm = normalize_posix(orig)
            if orig_norm and orig_norm not in seen:
                seen[orig_norm] = xy
    return sorted((xy, p) for p, xy in seen.items())


def _is_ephemeral_bytecode(rel_path: str) -> bool:
    """Return True for Python bytecode caches that test runners create automatically."""
    norm = normalize_posix(rel_path)
    parts = norm.split("/")
    return "__pycache__" in parts[:-1] or norm.endswith((".pyc", ".pyo"))


def compute_fingerprint(
    ctx: RepoContext,
    exclude_docs: bool = False,
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute a deterministic fingerprint without mutating .git/index or .git/objects."""
    status_res = run_git_bytes(["status", "--porcelain=v1", "-z", "-uall"], ctx.repo_root)
    if status_res.returncode != 0:
        raise ProveError(
            f"git status failed: {status_res.stderr.decode('utf-8', errors='replace').strip()}"
        )
    raw_entries = _parse_porcelain_z(status_res.stdout)

    cached_raw_res = run_git_bytes(["diff", "--cached", "--raw", "-z"], ctx.repo_root)
    staged_digest = hashlib.sha256(cached_raw_res.stdout).hexdigest() if cached_raw_res.returncode == 0 else "ERROR"

    excluded_docs: list[str] = []
    files: dict[str, str] = {}
    records: list[dict[str, str]] = []

    for xy, rel in raw_entries:
        if xy == "??" and _is_ephemeral_bytecode(rel):
            continue
        if exclude_docs and is_doc_file(rel, config):
            excluded_docs.append(rel)
            continue
        full = ctx.repo_root / rel
        if os.path.islink(full):
            target = os.readlink(full)
            val = f"SYMLINK:{target}"
            files[rel] = val
            records.append({"path": rel, "type": "symlink", "value": target})
        elif not full.exists():
            val = "DELETED"
            files[rel] = val
            records.append({"path": rel, "type": "deleted", "value": "DELETED"})
        elif full.is_file():
            try:
                mode = oct(full.stat().st_mode & 0o777)
                digest = sha256_file_stream(full)
            except OSError as exc:
                raise ProveError(f"Failed to hash '{rel}': {exc}") from exc
            val = f"FILE:{mode}:{digest}"
            files[rel] = val
            records.append({"path": rel, "type": "file", "mode": mode, "sha256": digest})
        else:
            val = f"OTHER"
            files[rel] = val
            records.append({"path": rel, "type": "other", "value": "OTHER"})

    records.sort(key=lambda r: r["path"])
    payload = {
        "head": ctx.head,
        "staged_raw_sha256": staged_digest,
        "files": records,
    }
    fp = sha256_text(canonical_json(payload))
    return {
        "fingerprint": fp,
        "head": ctx.head,
        "staged_raw_sha256": staged_digest,
        "files": files,
        "excluded_docs": sorted(excluded_docs),
    }


def diff_fingerprints(recorded_files: dict[str, str], current_files: dict[str, str]) -> dict[str, list[str]]:
    """Return sorted added, modified, and deleted paths between two file hash maps."""
    rec_keys = set(recorded_files.keys())
    cur_keys = set(current_files.keys())
    added = sorted(cur_keys - rec_keys)
    deleted = sorted(rec_keys - cur_keys)
    modified = sorted(k for k in (rec_keys & cur_keys) if recorded_files[k] != current_files[k])
    return {"added": added, "modified": modified, "deleted": deleted}


# ---------------------------------------------------------------------------
# Proof Receipt Storage & Runner
# ---------------------------------------------------------------------------

def default_receipt_path(ctx: RepoContext) -> Path:
    return ctx.git_dir / RECEIPT_DIR_NAME / RECEIPT_FILE_NAME


def receipt_integrity_digest(receipt: dict[str, Any]) -> str:
    body = {k: v for k, v in receipt.items() if k != "integrity_sha256"}
    return sha256_text(canonical_json(body))


def read_receipt_store(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {"schema_version": SCHEMA_VERSION, "receipts": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ProveError(f"Corrupt receipt store at '{path}': {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("receipts"), dict):
        raise ProveError(f"Invalid receipt store schema at '{path}'.")
    return data


def write_receipt_store(path: Path, store: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(store, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def truncate_tail(text: str, max_bytes: int = MAX_TAIL_BYTES) -> str:
    raw = text.encode("utf-8", errors="replace")
    if len(raw) <= max_bytes:
        return text
    return raw[-max_bytes:].decode("utf-8", errors="replace")


def detect_zero_tests(combined_output: str) -> str | None:
    for pat in ZERO_TEST_PATTERNS:
        m = pat.search(combined_output)
        if m:
            return m.group(0)
    return None


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _parse_iso_utc(value: str) -> datetime | None:
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def cmd_run(args: argparse.Namespace) -> int:
    ctx = resolve_repo_context()
    config = load_config(ctx.repo_root)
    receipt_path = Path(args.receipt_path).resolve() if args.receipt_path else default_receipt_path(ctx)
    label = args.label or "default"

    argv = list(args.command or [])
    if argv and argv[0] == "--":
        argv = argv[1:]
    if bool(args.shell_cmd) == bool(argv):
        raise ProveError("Specify either --shell-cmd '<cmd>' OR '-- <cmd> [args...]' (not both).")

    execution_mode = "shell" if args.shell_cmd else "argv"
    cmd_display = args.shell_cmd if args.shell_cmd else argv
    pre = compute_fingerprint(ctx, exclude_docs=False, config=config)

    started_dt = _utc_now()
    t0 = time.monotonic()
    timed_out = False
    stdout_text = ""
    stderr_text = ""
    exit_code: int | None = None

    try:
        if args.shell_cmd:
            proc = subprocess.run(
                args.shell_cmd,
                cwd=str(ctx.cwd),
                shell=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=args.timeout,
                check=False,
            )
        else:
            proc = subprocess.run(
                argv,
                cwd=str(ctx.cwd),
                shell=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=args.timeout,
                check=False,
            )
        exit_code = proc.returncode
        stdout_text = proc.stdout or ""
        stderr_text = proc.stderr or ""
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        stdout_text = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        stderr_text = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
    except OSError as exc:
        raise ProveError(f"Failed to execute command: {exc}") from exc

    finished_dt = _utc_now()
    duration_ms = int((time.monotonic() - t0) * 1000)
    post = compute_fingerprint(ctx, exclude_docs=False, config=config)
    tree_mutated = pre["fingerprint"] != post["fingerprint"]

    combined = f"{stdout_text}\n{stderr_text}"
    zero_test_warning = detect_zero_tests(combined) if (exit_code == 0 and not timed_out) else None

    try:
        cwd_rel = normalize_posix(str(ctx.cwd.relative_to(ctx.repo_root))) or "."
    except ValueError:
        cwd_rel = "."

    receipt: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "label": label,
        "repo_root": str(ctx.repo_root),
        "head": post["head"],
        "pre_fingerprint": pre["fingerprint"],
        "post_fingerprint": post["fingerprint"],
        "file_hashes": post["files"],
        "tree_mutated_during_run": tree_mutated,
        "command": cmd_display,
        "execution_mode": execution_mode,
        "cwd_rel": cwd_rel,
        "exit_code": exit_code,
        "timed_out": timed_out,
        "started_at_utc": started_dt.isoformat(),
        "finished_at_utc": finished_dt.isoformat(),
        "duration_ms": duration_ms,
        "stdout_tail": truncate_tail(stdout_text),
        "stderr_tail": truncate_tail(stderr_text),
        "output_sha256": sha256_text(combined),
        "zero_test_warning": zero_test_warning,
        "allow_zero_tests": bool(args.allow_zero_tests),
    }
    receipt["integrity_sha256"] = receipt_integrity_digest(receipt)

    store = read_receipt_store(receipt_path) if receipt_path.exists() else {"schema_version": SCHEMA_VERSION, "receipts": {}}
    store["receipts"][label] = receipt
    write_receipt_store(receipt_path, store)

    ok = (not timed_out) and exit_code == 0 and (not zero_test_warning or args.allow_zero_tests)
    ret_code = EXIT_OK if ok else EXIT_FAIL

    next_action = "Run `prove.py audit` to verify quality rules and proof freshness."
    if timed_out:
        next_action = f"Command timed out after {args.timeout}s. Fix the hang or increase --timeout."
    elif exit_code != 0:
        next_action = f"Command exited {exit_code}. Fix failing tests before running audit."
    elif zero_test_warning and not args.allow_zero_tests:
        next_action = f"Zero tests detected ('{zero_test_warning}'). Fix test discovery or pass --allow-zero-tests."

    if args.json:
        print(json.dumps({
            "schema_version": SCHEMA_VERSION,
            "tool": TOOL_NAME,
            "version": TOOL_VERSION,
            "action": "run",
            "status": "pass" if ok else "fail",
            "exit_code": ret_code,
            "receipt_path": str(receipt_path),
            "receipt": receipt,
            "next_action": next_action,
        }, indent=2))
    else:
        status_word = "PASS" if ok else "FAIL"
        print(f"[{status_word}] label={label} exit={exit_code} timed_out={timed_out} duration={duration_ms}ms mutated={tree_mutated}")
        if zero_test_warning:
            print(f"WARNING: zero-test indicator matched: {zero_test_warning}")
        print(f"Receipt: {receipt_path}")
        print(f"Next Action: {next_action}")
    return ret_code


def _evaluate_receipt(
    label: str,
    receipt: dict[str, Any],
    ctx: RepoContext,
    current_fp: dict[str, Any],
    max_age_minutes: float | None,
    allow_zero_tests: bool,
    exclude_docs: bool,
    config: dict[str, Any] | None = None,
) -> tuple[str, list[Finding]]:
    """Evaluate a single receipt for proof_freshness. Returns (proof_status, findings)."""
    findings: list[Finding] = []
    expected_digest = receipt_integrity_digest(receipt)
    if receipt.get("integrity_sha256") != expected_digest:
        findings.append(Finding(
            id="PROOF_CORRUPT", rule="proof_freshness", severity="BLOCK", confidence="high",
            file=f"<git_dir>/specra-prove/latest.json:{label}", line=0,
            message=f"Receipt integrity digest mismatch for label '{label}'.",
            evidence=f"stored={receipt.get('integrity_sha256')} computed={expected_digest}",
            remediation="Re-run verification via `prove.py run` to regenerate an intact receipt.",
        ))
        return "INVALID", findings

    if receipt.get("timed_out") or receipt.get("exit_code") != 0:
        findings.append(Finding(
            id="PROOF_FAILED", rule="proof_freshness", severity="BLOCK", confidence="high",
            file=f"<git_dir>/specra-prove/latest.json:{label}", line=0,
            message=f"Recorded proof run '{label}' failed (exit={receipt.get('exit_code')}, timed_out={receipt.get('timed_out')}).",
            evidence=str(receipt.get("stderr_tail", ""))[-240:].strip(),
            remediation="Fix the failing verification command and re-run `prove.py run`.",
        ))
        return "INVALID", findings

    if receipt.get("tree_mutated_during_run"):
        findings.append(Finding(
            id="PROOF_TREE_MUTATED", rule="proof_freshness", severity="BLOCK", confidence="high",
            file=f"<git_dir>/specra-prove/latest.json:{label}", line=0,
            message=f"Working tree mutated during proof run '{label}'.",
            evidence=f"pre={receipt.get('pre_fingerprint')[:12]} post={receipt.get('post_fingerprint')[:12]}",
            remediation="Ensure verification does not modify tracked/untracked files, then re-run `prove.py run`.",
        ))
        return "INVALID", findings

    ztw = receipt.get("zero_test_warning")
    if ztw and not (allow_zero_tests or receipt.get("allow_zero_tests")):
        findings.append(Finding(
            id="PROOF_ZERO_TESTS", rule="proof_freshness", severity="BLOCK", confidence="high",
            file=f"<git_dir>/specra-prove/latest.json:{label}", line=0,
            message=f"Proof run '{label}' matched zero-test indicator.",
            evidence=str(ztw),
            remediation="Fix test discovery so real tests execute, then re-run `prove.py run`.",
        ))
        return "INVALID", findings

    if max_age_minutes is not None:
        fin = _parse_iso_utc(str(receipt.get("finished_at_utc", "")))
        if fin is None:
            findings.append(Finding(
                id="PROOF_CORRUPT", rule="proof_freshness", severity="BLOCK", confidence="high",
                file=f"<git_dir>/specra-prove/latest.json:{label}", line=0,
                message=f"Invalid finished_at_utc timestamp in receipt '{label}'.",
                evidence=str(receipt.get("finished_at_utc")),
                remediation="Re-run verification via `prove.py run`.",
            ))
            return "INVALID", findings
        age_min = (_utc_now() - fin).total_seconds() / 60.0
        if age_min > max_age_minutes:
            findings.append(Finding(
                id="PROOF_EXPIRED", rule="proof_freshness", severity="BLOCK", confidence="high",
                file=f"<git_dir>/specra-prove/latest.json:{label}", line=0,
                message=f"Proof run '{label}' is {age_min:.1f} min old (limit {max_age_minutes} min).",
                evidence=f"finished_at_utc={receipt.get('finished_at_utc')}",
                remediation="Re-run `prove.py run` to refresh proof.",
            ))
            return "STALE", findings

    # Compare fingerprints (or file maps when exclude_docs=True)
    rec_files = dict(receipt.get("file_hashes") or {})
    cur_files = dict(current_fp.get("files") or {})
    if exclude_docs:
        excluded_set = set(current_fp.get("excluded_docs") or [])
        rec_files = {k: v for k, v in rec_files.items() if k not in excluded_set and not is_doc_file(k, config)}
        cur_files = {k: v for k, v in cur_files.items() if k not in excluded_set}
        head_changed = receipt.get("head") != current_fp.get("head")
        drifted = diff_fingerprints(rec_files, cur_files)
        is_stale = head_changed or any(drifted.values())
    else:
        drifted = diff_fingerprints(rec_files, cur_files)
        is_stale = receipt.get("post_fingerprint") != current_fp["fingerprint"]

    if is_stale:
        parts = []
        if receipt.get("head") != current_fp.get("head"):
            parts.append(f"HEAD changed ({str(receipt.get('head'))[:8]} -> {current_fp['head'][:8]})")
        for kind in ("added", "modified", "deleted"):
            if drifted[kind]:
                parts.append(f"{kind}: {', '.join(drifted[kind])}")
        if not parts:
            parts.append("staged index state changed since proof run")
        findings.append(Finding(
            id="PROOF_STALE", rule="proof_freshness", severity="BLOCK", confidence="high",
            file=f"<git_dir>/specra-prove/latest.json:{label}", line=0,
            message=f"Proof run '{label}' is stale relative to live working tree.",
            evidence="; ".join(parts),
            remediation="Re-run `prove.py run` after your final edits.",
        ))
        return "STALE", findings

    if ztw:
        findings.append(Finding(
            id="PROOF_ZERO_TESTS_ALLOWED", rule="proof_freshness", severity="WARN", confidence="high",
            file=f"<git_dir>/specra-prove/latest.json:{label}", line=0,
            message=f"Proof run '{label}' passed with --allow-zero-tests despite zero-test output.",
            evidence=str(ztw),
            remediation="Confirm zero-test execution was intentional and inform the user.",
        ))

    return "VALID", findings


def cmd_status(args: argparse.Namespace) -> int:
    ctx = resolve_repo_context()
    config = load_config(ctx.repo_root)
    receipt_path = Path(args.receipt_path).resolve() if args.receipt_path else default_receipt_path(ctx)
    cur_fp = compute_fingerprint(ctx, exclude_docs=args.ignore_docs_for_proof, config=config)

    if not receipt_path.is_file():
        payload = {
            "schema_version": SCHEMA_VERSION, "tool": TOOL_NAME, "version": TOOL_VERSION,
            "action": "status", "status": "missing", "receipt_path": str(receipt_path),
            "fingerprint": cur_fp["fingerprint"], "excluded_docs": cur_fp["excluded_docs"],
            "receipts": {}, "next_action": "Run `prove.py run -- <test-cmd>` to create a proof receipt.",
        }
        if args.json:
            print(json.dumps(payload, indent=2))
        else:
            print(f"[MISSING] No proof receipt found at {receipt_path}")
            print(f"Next Action: {payload['next_action']}")
        return EXIT_FAIL

    store = read_receipt_store(receipt_path)
    receipts = store.get("receipts", {})
    labels = [args.label] if args.label else sorted(receipts.keys())
    statuses: dict[str, Any] = {}
    any_bad = False

    for lbl in labels:
        rec = receipts.get(lbl)
        if not rec:
            statuses[lbl] = {"proof_status": "MISSING", "drifted": {}, "findings": []}
            any_bad = True
            continue
        pstatus, finds = _evaluate_receipt(
            lbl, rec, ctx, cur_fp, args.max_age_minutes, False, args.ignore_docs_for_proof, config
        )
        rec_files = dict(rec.get("file_hashes") or {})
        if args.ignore_docs_for_proof:
            excluded_set = set(cur_fp.get("excluded_docs") or [])
            rec_files = {k: v for k, v in rec_files.items() if k not in excluded_set and not is_doc_file(k, config)}
        drifted = diff_fingerprints(rec_files, cur_fp["files"])
        fin = _parse_iso_utc(str(rec.get("finished_at_utc", "")))
        age_min = round((_utc_now() - fin).total_seconds() / 60.0, 2) if fin else None
        statuses[lbl] = {
            "proof_status": pstatus,
            "exit_code": rec.get("exit_code"),
            "timed_out": rec.get("timed_out"),
            "tree_mutated_during_run": rec.get("tree_mutated_during_run"),
            "zero_test_warning": rec.get("zero_test_warning"),
            "age_minutes": age_min,
            "drifted": drifted,
            "findings": [f.to_dict() for f in finds],
        }
        if pstatus != "VALID":
            any_bad = True

    next_action = "Proof receipts are fresh." if not any_bad else "Re-run `prove.py run` to refresh stale/failing receipts."
    if args.json:
        print(json.dumps({
            "schema_version": SCHEMA_VERSION, "tool": TOOL_NAME, "version": TOOL_VERSION,
            "action": "status", "status": "ok" if not any_bad else "stale",
            "receipt_path": str(receipt_path), "fingerprint": cur_fp["fingerprint"],
            "excluded_docs": cur_fp["excluded_docs"], "receipts": statuses, "next_action": next_action,
        }, indent=2))
    else:
        for lbl, info in statuses.items():
            print(f"[{info['proof_status']}] label={lbl} exit={info.get('exit_code')} age={info.get('age_minutes')}m mutated={info.get('tree_mutated_during_run')} zero_test={bool(info.get('zero_test_warning'))}")
            dr = info.get("drifted") or {}
            for kind in ("added", "modified", "deleted"):
                if dr.get(kind):
                    print(f"  {kind}: {', '.join(dr[kind])}")
        if cur_fp["excluded_docs"]:
            print(f"Excluded docs: {', '.join(cur_fp['excluded_docs'])}")
        print(f"Next Action: {next_action}")
    return EXIT_OK if not any_bad else EXIT_FAIL


def cmd_clean(args: argparse.Namespace) -> int:
    ctx = resolve_repo_context()
    removed = False
    if args.receipt_path:
        target = Path(args.receipt_path).resolve()
        if target.is_file():
            target.unlink()
            removed = True
        msg = f"Removed receipt file '{target}'." if removed else f"No receipt file at '{target}'."
    else:
        target_dir = ctx.git_dir / RECEIPT_DIR_NAME
        if target_dir.is_dir():
            shutil.rmtree(target_dir)
            removed = True
        msg = f"Removed receipt directory '{target_dir}'." if removed else f"No receipt directory at '{target_dir}'."

    if args.json:
        print(json.dumps({
            "schema_version": SCHEMA_VERSION, "tool": TOOL_NAME, "version": TOOL_VERSION,
            "action": "clean", "status": "ok", "removed": removed, "message": msg,
            "next_action": "Run `prove.py run` when ready to capture new proof.",
        }, indent=2))
    else:
        print(f"OK: {msg}")
    return EXIT_OK


def cmd_init(args: argparse.Namespace) -> int:
    ctx = resolve_repo_context()
    cfg_path = ctx.repo_root / CONFIG_REL_PATH
    if cfg_path.exists() and not args.force:
        msg = f"Config already exists at '{CONFIG_REL_PATH.as_posix()}' (use --force to overwrite)."
        if args.json:
            print(json.dumps({
                "schema_version": SCHEMA_VERSION, "tool": TOOL_NAME, "version": TOOL_VERSION,
                "action": "init", "status": "exists", "config_path": str(cfg_path),
                "message": msg, "next_action": "Pass --force to overwrite existing config.",
            }, indent=2))
        else:
            print(f"ERROR: {msg}", file=sys.stderr)
        return EXIT_FAIL

    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(json.dumps(DEFAULT_CONFIG, indent=2) + "\n", encoding="utf-8")
    msg = f"Created '{CONFIG_REL_PATH.as_posix()}'."
    if args.json:
        print(json.dumps({
            "schema_version": SCHEMA_VERSION, "tool": TOOL_NAME, "version": TOOL_VERSION,
            "action": "init", "status": "created", "config_path": str(cfg_path),
            "config": DEFAULT_CONFIG, "message": msg,
            "next_action": "Customize optional globs or run `prove.py run`.",
        }, indent=2))
    else:
        print(f"OK: {msg}")
    return EXIT_OK


# ---------------------------------------------------------------------------
# Diff Acquisition
# ---------------------------------------------------------------------------

def _git_show_text(ctx: RepoContext, rev: str, rel_path: str) -> str | None:
    res = run_git_bytes(["show", f"{rev}:{normalize_posix(rel_path)}"], ctx.repo_root)
    if res.returncode != 0:
        return None
    if is_binary_bytes(res.stdout):
        return None
    return normalize_newlines(res.stdout.decode("utf-8", errors="replace"))


def _resolve_base_rev(ctx: RepoContext, base_ref: str | None) -> str | None:
    if base_ref:
        verify = run_git_text(["rev-parse", "--verify", base_ref], ctx.repo_root)
        if verify.returncode != 0:
            raise ProveError(f"Unknown base ref: {base_ref}")
        if ctx.head != "UNBORN":
            mb = run_git_text(["merge-base", base_ref, "HEAD"], ctx.repo_root)
            if mb.returncode == 0 and mb.stdout.strip():
                return mb.stdout.strip()
        return verify.stdout.strip()
    return None if ctx.head == "UNBORN" else "HEAD"


def _parse_name_status_z(raw: bytes) -> list[tuple[str, str | None, str]]:
    """Parse `git diff --name-status -z -M` entries into (status, old_path, new_path)."""
    tokens = raw.split(b"\x00")
    entries: list[tuple[str, str | None, str]] = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        i += 1
        if not tok:
            continue
        code = tok.decode("utf-8", errors="replace")
        kind = code[0]
        if kind in {"R", "C"} and i + 1 < len(tokens):
            old_p = normalize_posix(tokens[i].decode("utf-8", errors="replace"))
            new_p = normalize_posix(tokens[i + 1].decode("utf-8", errors="replace"))
            i += 2
            entries.append((kind, old_p, new_p))
        elif i < len(tokens):
            p = normalize_posix(tokens[i].decode("utf-8", errors="replace"))
            i += 1
            entries.append((kind, None if kind == "A" else p, p))
    return entries


def _parse_unified_diff(diff_text: str) -> dict[str, tuple[list[tuple[int, str]], list[tuple[int, str]]]]:
    """Parse unified diff into {new_path: (added[(lineno, text)], removed[(lineno, text)])}."""
    result: dict[str, tuple[list[tuple[int, str]], list[tuple[int, str]]]] = {}
    cur_path: str | None = None
    old_line = 0
    new_line = 0
    hunk_re = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")

    for line in normalize_newlines(diff_text).splitlines():
        if line.startswith("diff --git "):
            cur_path = None
        elif line.startswith("+++ "):
            target = line[4:].split("\t", 1)[0].strip()
            if target == "/dev/null":
                continue
            if len(target) >= 2 and target[0] == '"' and target[-1] == '"':
                target = target[1:-1]
            if target.startswith("b/"):
                target = target[2:]
            cur_path = normalize_posix(target)
            result.setdefault(cur_path, ([], []))
        elif line.startswith("--- ") and cur_path is None:
            src = line[4:].split("\t", 1)[0].strip()
            if src != "/dev/null":
                if len(src) >= 2 and src[0] == '"' and src[-1] == '"':
                    src = src[1:-1]
                if src.startswith("a/"):
                    src = src[2:]
                cur_path = normalize_posix(src)
                result.setdefault(cur_path, ([], []))
        elif line.startswith("@@ ") and cur_path is not None:
            m = hunk_re.match(line)
            if m:
                old_line = int(m.group(1))
                new_line = int(m.group(2))
        elif cur_path is not None:
            if line.startswith("+") and not line.startswith("+++"):
                result[cur_path][0].append((new_line, line[1:]))
                new_line += 1
            elif line.startswith("-") and not line.startswith("---"):
                result[cur_path][1].append((old_line, line[1:]))
                old_line += 1
            elif line.startswith(" "):
                old_line += 1
                new_line += 1
    return result


def acquire_diff(ctx: RepoContext, base_ref: str | None) -> tuple[str, list[DiffFile]]:
    """Collect tracked diff (vs HEAD or --base) plus all untracked non-ignored files."""
    resolved_base = _resolve_base_rev(ctx, base_ref)
    diff_files: list[DiffFile] = []
    seen_paths: set[str] = set()

    if resolved_base is not None:
        ns_res = run_git_bytes(
            ["diff", "--no-color", "--no-ext-diff", "-M", "--name-status", "-z", resolved_base],
            ctx.repo_root,
        )
        if ns_res.returncode != 0:
            raise ProveError(f"git diff --name-status failed: {ns_res.stderr.decode('utf-8', errors='replace').strip()}")
        patch_res = run_git_text(
            ["diff", "--no-color", "--no-ext-diff", "-M", "-U0", resolved_base],
            ctx.repo_root,
        )
        parsed_patch = _parse_unified_diff(patch_res.stdout) if patch_res.returncode == 0 else {}

        for status, old_p, new_p in _parse_name_status_z(ns_res.stdout):
            seen_paths.add(new_p)
            full_new = ctx.repo_root / new_p
            is_bin = False
            old_text: str | None = None
            new_text: str | None = None

            if status in {"M", "D", "R", "C"} and old_p:
                old_text = _git_show_text(ctx, resolved_base, old_p)
            if status != "D" and full_new.is_file():
                if is_binary_file(full_new):
                    is_bin = True
                else:
                    new_text = read_text_utf8(full_new)
            added, removed = parsed_patch.get(new_p, parsed_patch.get(old_p or "", ([], [])))
            if status == "A" and not added and new_text is not None:
                added = [(i, ln) for i, ln in enumerate(new_text.splitlines(), 1)]
            diff_files.append(DiffFile(
                status=status, old_path=old_p, new_path=new_p, is_binary=is_bin,
                added_lines=added, removed_lines=removed, old_text=old_text, new_text=new_text,
            ))
    else:
        # Unborn HEAD: staged files only come from --cached
        ns_res = run_git_bytes(
            ["diff", "--cached", "--no-color", "--no-ext-diff", "-M", "--name-status", "-z"],
            ctx.repo_root,
        )
        if ns_res.returncode == 0:
            for status, old_p, new_p in _parse_name_status_z(ns_res.stdout):
                seen_paths.add(new_p)
                full_new = ctx.repo_root / new_p
                is_bin = full_new.is_file() and is_binary_file(full_new)
                new_text = read_text_utf8(full_new) if (full_new.is_file() and not is_bin) else None
                added = [(i, ln) for i, ln in enumerate((new_text or "").splitlines(), 1)] if new_text else []
                diff_files.append(DiffFile(
                    status="A", old_path=None, new_path=new_p, is_binary=is_bin,
                    added_lines=added, removed_lines=[], old_text=None, new_text=new_text,
                ))

    # Untracked non-ignored files
    untracked_res = run_git_bytes(["ls-files", "--others", "--exclude-standard", "-z"], ctx.repo_root)
    if untracked_res.returncode == 0:
        for tok in untracked_res.stdout.split(b"\x00"):
            if not tok:
                continue
            rel = normalize_posix(tok.decode("utf-8", errors="replace"))
            if not rel or rel in seen_paths:
                continue
            full = ctx.repo_root / rel
            if not full.is_file():
                continue
            is_bin = is_binary_file(full)
            new_text = read_text_utf8(full) if not is_bin else None
            added = [(i, ln) for i, ln in enumerate((new_text or "").splitlines(), 1)] if new_text else []
            diff_files.append(DiffFile(
                status="U", old_path=None, new_path=rel, is_binary=is_bin,
                added_lines=added, removed_lines=[], old_text=None, new_text=new_text,
            ))

    label = base_ref if base_ref else ("HEAD" if ctx.head != "UNBORN" else "UNBORN")
    return label, diff_files


# ---------------------------------------------------------------------------
# Dual-Tier Parsing: Python AST + Non-Python Lexical Scanner
# ---------------------------------------------------------------------------

def strip_comments_and_strings(text: str, ext: str) -> str:
    """Replace comments and string literal bodies with spaces, preserving newlines."""
    out: list[str] = []
    n = len(text)
    i = 0
    hash_comments = ext in {".py", ".pyi"}
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        # Line comments
        if (not hash_comments and ch == "/" and nxt == "/") or (hash_comments and ch == "#"):
            while i < n and text[i] != "\n":
                out.append(" ")
                i += 1
            continue
        # Block comments /* ... */
        if not hash_comments and ch == "/" and nxt == "*":
            out.append("  ")
            i += 2
            while i < n:
                if text[i] == "*" and i + 1 < n and text[i + 1] == "/":
                    out.append("  ")
                    i += 2
                    break
                out.append("\n" if text[i] == "\n" else " ")
                i += 1
            continue
        # Rust/Go raw strings or normal quoted strings
        if ch in {'"', "'", "`"}:
            quote = ch
            out.append(" ")
            i += 1
            while i < n:
                c = text[i]
                if c == "\\" and quote != "`" and i + 1 < n:
                    out.append("\n" if text[i + 1] == "\n" else "  ")
                    i += 2
                    continue
                if c == quote:
                    out.append(" ")
                    i += 1
                    break
                out.append("\n" if c == "\n" else " ")
                i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _ast_parse_safe(text: str | None) -> ast.Module | None:
    if text is None:
        return None
    try:
        return ast.parse(text)
    except SyntaxError:
        return None


def _expr_key(node: ast.AST) -> str:
    try:
        return ast.dump(node, include_attributes=False)
    except Exception:
        return ""


def _is_test_func_node(node: ast.FunctionDef | ast.AsyncFunctionDef, in_testcase: bool) -> bool:
    if node.name.startswith("test_") or node.name == "test":
        return True
    return in_testcase and node.name.startswith("test")


def _collect_py_functions(tree: ast.Module) -> tuple[dict[str, ast.FunctionDef | ast.AsyncFunctionDef], dict[str, ast.FunctionDef | ast.AsyncFunctionDef]]:
    """Return (test_funcs_by_qualname, all_local_helpers_by_name)."""
    tests: dict[str, ast.FunctionDef | ast.AsyncFunctionDef] = {}
    helpers: dict[str, ast.FunctionDef | ast.AsyncFunctionDef] = {}

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            helpers[node.name] = node
            if _is_test_func_node(node, False):
                tests[node.name] = node
        elif isinstance(node, ast.ClassDef):
            is_tc = any(
                (isinstance(b, ast.Name) and "TestCase" in b.id)
                or (isinstance(b, ast.Attribute) and "TestCase" in b.attr)
                for b in node.bases
            ) or node.name.startswith("Test")
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    qname = f"{node.name}.{item.name}"
                    helpers[item.name] = item
                    helpers[qname] = item
                    if _is_test_func_node(item, is_tc):
                        tests[qname] = item
    return tests, helpers


def _count_direct_assertions(node: ast.AST) -> tuple[int, int, int]:
    """Return (total_asserts, strict_asserts, loose_asserts) directly inside node."""
    total = 0
    strict = 0
    loose = 0
    for child in ast.walk(node):
        if isinstance(child, ast.Assert):
            total += 1
            if isinstance(child.test, ast.Compare) and any(isinstance(op, ast.Eq) for op in child.test.ops):
                strict += 1
            elif isinstance(child.test, ast.Compare) and any(isinstance(op, ast.IsNot) for op in child.test.ops):
                loose += 1
        elif isinstance(child, ast.Call):
            fn_name = ""
            if isinstance(child.func, ast.Attribute):
                fn_name = child.func.attr
                if isinstance(child.func.value, ast.Name) and child.func.value.id == "pytest" and fn_name == "raises":
                    total += 1
                    strict += 1
                    continue
            elif isinstance(child.func, ast.Name):
                fn_name = child.func.id
            if fn_name.startswith("assert") or fn_name.startswith("assert_"):
                total += 1
                if fn_name in STRICT_ASSERT_NAMES:
                    strict += 1
                elif fn_name in LOOSE_ASSERT_NAMES:
                    loose += 1
    return total, strict, loose


def _effective_assertions(
    func: ast.FunctionDef | ast.AsyncFunctionDef,
    helpers: dict[str, ast.FunctionDef | ast.AsyncFunctionDef],
    depth: int = 0,
    visited: set[str] | None = None,
) -> tuple[int, int, int]:
    """Count assertions in func plus directly called local helper functions (bounded depth)."""
    seen = set(visited or ())
    seen.add(func.name)
    total, strict, loose = _count_direct_assertions(func)
    if depth >= 3:
        return total, strict, loose
    for child in ast.walk(func):
        if isinstance(child, ast.Call):
            target = None
            if isinstance(child.func, ast.Name) and child.func.id in helpers:
                target = helpers[child.func.id]
            elif (
                isinstance(child.func, ast.Attribute)
                and isinstance(child.func.value, ast.Name)
                and child.func.value.id == "self"
                and child.func.attr in helpers
            ):
                target = helpers[child.func.attr]
            if target is not None and target.name not in seen and not target.name.startswith("test_"):
                ht, hs, hl = _effective_assertions(target, helpers, depth + 1, seen)
                total += ht
                strict += hs
                loose += hl
    return total, strict, loose


def _is_tautology_node(node: ast.AST) -> str | None:
    if isinstance(node, ast.Assert):
        t = node.test
        if isinstance(t, ast.Constant) and t.value is True:
            return "assert True"
        if isinstance(t, ast.Compare) and len(t.ops) == 1 and len(t.comparators) == 1:
            op = t.ops[0]
            if isinstance(op, (ast.Eq, ast.Is)) and _expr_key(t.left) == _expr_key(t.comparators[0]):
                return ast.unparse(node) if hasattr(ast, "unparse") else "tautological assert"
    elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        if node.func.attr in {"assertEqual", "assertIs"} and len(node.args) >= 2:
            if _expr_key(node.args[0]) == _expr_key(node.args[1]):
                return ast.unparse(node) if hasattr(ast, "unparse") else f"{node.func.attr}(x, x)"
    return None


def _handler_exception_names(handler: ast.ExceptHandler) -> set[str]:
    if handler.type is None:
        return {"BARE"}
    if isinstance(handler.type, ast.Name):
        return {handler.type.id}
    if isinstance(handler.type, ast.Tuple):
        return {elt.id for elt in handler.type.elts if isinstance(elt, ast.Name)}
    return set()


def _body_is_pass_only(body: list[ast.stmt]) -> bool:
    if not body:
        return True
    for stmt in body:
        if isinstance(stmt, ast.Pass):
            continue
        if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant) and stmt.value.value in (...,):
            continue
        return False
    return True


def _body_returns_constant_or_continue(body: list[ast.stmt]) -> bool:
    if len(body) != 1:
        return False
    stmt = body[0]
    if isinstance(stmt, ast.Continue):
        return True
    if isinstance(stmt, ast.Return):
        val = stmt.value
        if val is None:
            return True
        if isinstance(val, ast.Constant) and val.value in (None, "", False):
            return True
        if isinstance(val, (ast.List, ast.Tuple, ast.Set)) and not val.elts:
            return True
        if isinstance(val, ast.Dict) and not val.keys:
            return True
    return False


def _decorator_name(dec: ast.expr) -> str:
    if isinstance(dec, ast.Call):
        return _decorator_name(dec.func)
    if isinstance(dec, ast.Name):
        return dec.id
    if isinstance(dec, ast.Attribute):
        prefix = _decorator_name(dec.value)
        return f"{prefix}.{dec.attr}" if prefix else dec.attr
    return ""


def _collect_all_exports(tree: ast.Module) -> set[str]:
    exports: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for tgt in node.targets:
                if isinstance(tgt, ast.Name) and tgt.id == "__all__":
                    if isinstance(node.value, (ast.List, ast.Tuple, ast.Set)):
                        for elt in node.value.elts:
                            if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                                exports.add(elt.value)
    return exports


# ---------------------------------------------------------------------------
# Rule Engine
# ---------------------------------------------------------------------------

def _check_test_tampering(df: DiffFile, config: dict[str, Any], parser_modes: set[str]) -> list[Finding]:
    if not is_test_file(df.new_path, config) and not (df.old_path and is_test_file(df.old_path, config)):
        return []
    findings: list[Finding] = []
    ext = Path(df.new_path).suffix.lower()

    # Deleted test file without rename
    if df.status == "D":
        findings.append(Finding(
            id="TEST_FILE_DELETED", rule="test_tampering", severity="BLOCK", confidence="high",
            file=df.new_path, line=0,
            message=f"Test file '{df.new_path}' was deleted without a detected rename.",
            evidence="git diff status D",
            remediation="Restore the test file or move it cleanly with `git mv` so coverage is preserved.",
        ))
        return findings

    added_line_nums = {ln for ln, _ in df.added_lines}

    # Skip / xfail / ignore / focus markers on newly added lines (comments stripped)
    if df.new_text is not None:
        stripped_new = strip_comments_and_strings(df.new_text, ext)
        stripped_lines = stripped_new.splitlines()
        raw_lines = df.new_text.splitlines()
        for ln, raw_line in df.added_lines:
            if COMMENTED_ASSERT_RE.match(raw_line):
                findings.append(Finding(
                    id="TEST_ASSERT_COMMENTED_OUT", rule="test_tampering", severity="WARN", confidence="medium",
                    file=df.new_path, line=ln,
                    message="Newly added commented-out assertion in test file.",
                    evidence=raw_line.strip(),
                    remediation="Re-enable or delete obsolete assertion explicitly with justification.",
                ))
                continue
            # Skip markers can sit in decorators (@...) or code calls; ignore pure comments
            clean_ln = stripped_lines[ln - 1] if 1 <= ln <= len(stripped_lines) else raw_line
            if raw_line.lstrip().startswith(("#", "//")):
                continue
            for label, pat in SKIP_MARKER_PATTERNS:
                if pat.search(clean_ln) or (label == "Rust ignore" and pat.search(raw_line)):
                    findings.append(Finding(
                        id="TEST_SKIP_ADDED", rule="test_tampering", severity="BLOCK", confidence="high",
                        file=df.new_path, line=ln,
                        message=f"Added test skip/xfail/ignore/focus marker ({label}).",
                        evidence=raw_line.strip(),
                        remediation="Remove the skip/only marker and make the test pass deterministically.",
                    ))
                    break

    # Python AST comparison
    if ext in PYTHON_EXTENSIONS:
        parser_modes.add("python-ast")
        old_tree = _ast_parse_safe(df.old_text)
        new_tree = _ast_parse_safe(df.new_text)

        if old_tree is not None and new_tree is not None:
            old_tests, old_helpers = _collect_py_functions(old_tree)
            new_tests, new_helpers = _collect_py_functions(new_tree)

            removed_names = set(old_tests.keys()) - set(new_tests.keys())
            added_names = set(new_tests.keys()) - set(old_tests.keys())
            if removed_names and len(new_tests) < len(old_tests):
                for name in sorted(removed_names):
                    findings.append(Finding(
                        id="TEST_FUNC_DELETED", rule="test_tampering", severity="BLOCK", confidence="high",
                        file=df.new_path, line=old_tests[name].lineno,
                        message=f"Test function/method '{name}' was deleted (net test count dropped {len(old_tests)} -> {len(new_tests)}).",
                        evidence=f"removed={sorted(removed_names)} added={sorted(added_names)}",
                        remediation="Restore the removed test or preserve equivalent test coverage.",
                    ))

            for name in sorted(set(old_tests.keys()) & set(new_tests.keys())):
                ot, os_, ol = _effective_assertions(old_tests[name], old_helpers)
                nt, ns, nl = _effective_assertions(new_tests[name], new_helpers)
                if nt < ot:
                    findings.append(Finding(
                        id="TEST_ASSERT_DROP", rule="test_tampering", severity="BLOCK", confidence="high",
                        file=df.new_path, line=new_tests[name].lineno,
                        message=f"Assertion count dropped in '{name}' ({ot} -> {nt}).",
                        evidence=f"before={ot} after={nt} (includes local helpers)",
                        remediation="Restore the removed assertion(s) or prove equivalent strictness.",
                    ))
                elif ns < os_ and nl > ol:
                    findings.append(Finding(
                        id="TEST_ASSERT_WEAKENED", rule="test_tampering", severity="WARN", confidence="medium",
                        file=df.new_path, line=new_tests[name].lineno,
                        message=f"Assertions weakened in '{name}': strict {os_}->{ns}, loose {ol}->{nl}.",
                        evidence=f"strict={os_}->{ns}, loose={ol}->{nl}",
                        remediation="Keep strict equality/type assertions where exact behavior is expected.",
                    ))

        if new_tree is not None:
            new_tests, _ = _collect_py_functions(new_tree)
            for node in ast.walk(new_tree):
                ln = getattr(node, "lineno", 0)
                if ln not in added_line_nums and df.status not in {"A", "U"}:
                    continue
                taut = _is_tautology_node(node)
                if taut:
                    findings.append(Finding(
                        id="TEST_TAUTOLOGY", rule="test_tampering", severity="BLOCK", confidence="high",
                        file=df.new_path, line=ln,
                        message="Tautological assertion always passes and proves nothing.",
                        evidence=taut,
                        remediation="Assert actual computed output against an independent expected value.",
                    ))
            for tname, tnode in new_tests.items():
                for child in ast.walk(tnode):
                    if isinstance(child, ast.ExceptHandler):
                        ln = child.lineno
                        if ln not in added_line_nums and df.status not in {"A", "U"}:
                            continue
                        excs = _handler_exception_names(child)
                        if (excs & {"BARE", "AssertionError", "Exception", "BaseException"}) and _body_is_pass_only(child.body):
                            findings.append(Finding(
                                id="TEST_SWALLOWED_ASSERT", rule="test_tampering", severity="BLOCK", confidence="high",
                                file=df.new_path, line=ln,
                                message=f"Test '{tname}' swallows exception/assertion with pass.",
                                evidence=f"except {','.join(sorted(excs))}: pass",
                                remediation="Let assertions fail naturally or use pytest.raises/assertRaises.",
                            ))

    elif ext in CODE_EXTENSIONS:
        parser_modes.add("lexical-heuristic")
        if df.old_text is not None and df.new_text is not None:
            old_clean = strip_comments_and_strings(df.old_text, ext)
            new_clean = strip_comments_and_strings(df.new_text, ext)
            old_cnt = len(LEX_TEST_DECL_RE.findall(old_clean))
            new_cnt = len(LEX_TEST_DECL_RE.findall(new_clean))
            if new_cnt < old_cnt:
                findings.append(Finding(
                    id="TEST_FUNC_DELETED", rule="test_tampering", severity="BLOCK", confidence="medium",
                    file=df.new_path, line=1,
                    message=f"Declared test count dropped in '{df.new_path}' ({old_cnt} -> {new_cnt}).",
                    evidence=f"before={old_cnt} after={new_cnt}",
                    remediation="Restore deleted test block(s) or explain consolidation.",
                ))
            old_a = len(LEX_ASSERT_RE.findall(old_clean))
            new_a = len(LEX_ASSERT_RE.findall(new_clean))
            if new_a < old_a:
                findings.append(Finding(
                    id="TEST_ASSERT_DROP", rule="test_tampering", severity="BLOCK", confidence="medium",
                    file=df.new_path, line=1,
                    message=f"Assertion count dropped in '{df.new_path}' ({old_a} -> {new_a}).",
                    evidence=f"before={old_a} after={new_a}",
                    remediation="Restore removed assertions or refactor cleanly.",
                ))
            if ext in JS_TS_EXTENSIONS:
                os_ = len(LEX_STRICT_JS_RE.findall(old_clean))
                ns = len(LEX_STRICT_JS_RE.findall(new_clean))
                ol = len(LEX_LOOSE_JS_RE.findall(old_clean))
                nl = len(LEX_LOOSE_JS_RE.findall(new_clean))
                if ns < os_ and nl > ol:
                    findings.append(Finding(
                        id="TEST_ASSERT_WEAKENED", rule="test_tampering", severity="WARN", confidence="medium",
                        file=df.new_path, line=1,
                        message=f"Assertions weakened in '{df.new_path}': strict {os_}->{ns}, loose {ol}->{nl}.",
                        evidence=f"strict={os_}->{ns}, loose={ol}->{nl}",
                        remediation="Prefer exact matchers (toBe/toEqual/toStrictEqual).",
                    ))
        if df.new_text is not None:
            for ln, raw_line in df.added_lines:
                if raw_line.lstrip().startswith(("//", "/*", "*")):
                    continue
                for pat in TAUTOLOGY_LEX_PATTERNS:
                    if pat.search(raw_line):
                        findings.append(Finding(
                            id="TEST_TAUTOLOGY", rule="test_tampering", severity="BLOCK", confidence="high",
                            file=df.new_path, line=ln,
                            message="Tautological assertion always passes and proves nothing.",
                            evidence=raw_line.strip(),
                            remediation="Assert actual output against an independent expected value.",
                        ))
                        break
    return findings


def _check_error_swallowing(df: DiffFile, parser_modes: set[str]) -> list[Finding]:
    if df.status == "D" or df.new_text is None:
        return []
    ext = Path(df.new_path).suffix.lower()
    if not is_code_file(df.new_path):
        return []
    added_line_nums = {ln for ln, _ in df.added_lines}
    is_new_file = df.status in {"A", "U"}
    findings: list[Finding] = []

    if ext in PYTHON_EXTENSIONS:
        parser_modes.add("python-ast")
        new_tree = _ast_parse_safe(df.new_text)
        if new_tree is None:
            return []
        for node in ast.walk(new_tree):
            if not isinstance(node, ast.ExceptHandler):
                continue
            handler_lines = set(range(node.lineno, (getattr(node, "end_lineno", node.lineno) or node.lineno) + 1))
            if not is_new_file and not (handler_lines & added_line_nums):
                continue
            excs = _handler_exception_names(node)
            broad = bool(excs & {"BARE", "Exception", "BaseException"})
            if broad and _body_is_pass_only(node.body):
                findings.append(Finding(
                    id="ERROR_SWALLOWED_PASS", rule="error_swallowing", severity="BLOCK", confidence="high",
                    file=df.new_path, line=node.lineno,
                    message=f"Broad exception handler ({','.join(sorted(excs))}) silently passes.",
                    evidence=f"except {','.join(sorted(excs))}: pass",
                    remediation="Catch a specific exception, log context, or re-raise.",
                ))
            elif broad and _body_returns_constant_or_continue(node.body):
                findings.append(Finding(
                    id="ERROR_SWALLOWED_SILENT_RETURN", rule="error_swallowing", severity="WARN", confidence="medium",
                    file=df.new_path, line=node.lineno,
                    message=f"Broad exception handler ({','.join(sorted(excs))}) silently returns a constant or continues.",
                    evidence=f"except {','.join(sorted(excs))}: silent fallback",
                    remediation="Log the error or narrow the exception type.",
                ))
            elif (not broad) and excs and _body_is_pass_only(node.body):
                if is_test_file(df.new_path) and "AssertionError" in excs:
                    continue
                findings.append(Finding(
                    id="ERROR_SWALLOWED_TYPED_PASS", rule="error_swallowing", severity="WARN", confidence="medium",
                    file=df.new_path, line=node.lineno,
                    message=f"Typed exception handler ({','.join(sorted(excs))}) silently passes without comment/waiver.",
                    evidence=f"except ({', '.join(sorted(excs))}): pass",
                    remediation="Add explicit handling, logging, or justify with a valid waiver.",
                ))
    elif ext in JS_TS_EXTENSIONS:
        parser_modes.add("lexical-heuristic")
        stripped = strip_comments_and_strings(df.new_text, ext)
        # Preserve raw comments only for comment-only catch check
        for m in JS_EMPTY_CATCH_RE.finditer(stripped):
            ln = stripped.count("\n", 0, m.start()) + 1
            if is_new_file or ln in added_line_nums:
                findings.append(Finding(
                    id="ERROR_SWALLOWED_CATCH", rule="error_swallowing", severity="BLOCK", confidence="high",
                    file=df.new_path, line=ln,
                    message="Empty catch block silently swallows errors.",
                    evidence=m.group(0).strip(),
                    remediation="Handle, log, or rethrow the caught error.",
                ))
        for m in JS_DOT_CATCH_EMPTY_BODY_RE.finditer(stripped):
            ln = stripped.count("\n", 0, m.start()) + 1
            if is_new_file or ln in added_line_nums:
                findings.append(Finding(
                    id="ERROR_SWALLOWED_CATCH", rule="error_swallowing", severity="BLOCK", confidence="high",
                    file=df.new_path, line=ln,
                    message="Empty .catch(() => {}) silently swallows promise rejection.",
                    evidence=m.group(0).strip(),
                    remediation="Log or propagate the promise rejection.",
                ))
        for m in JS_EMPTY_DOT_CATCH_RE.finditer(stripped):
            if JS_DOT_CATCH_EMPTY_BODY_RE.fullmatch(m.group(0)):
                continue
            ln = stripped.count("\n", 0, m.start()) + 1
            if is_new_file or ln in added_line_nums:
                findings.append(Finding(
                    id="ERROR_SWALLOWED_SILENT_RETURN", rule="error_swallowing", severity="WARN", confidence="medium",
                    file=df.new_path, line=ln,
                    message="Promise .catch() silently returns null/undefined.",
                    evidence=m.group(0).strip(),
                    remediation="Log the error or propagate failure explicitly.",
                ))
        for m in JS_COMMENT_ONLY_CATCH_RE.finditer(df.new_text):
            ln = df.new_text.count("\n", 0, m.start()) + 1
            if is_new_file or ln in added_line_nums:
                findings.append(Finding(
                    id="ERROR_SWALLOWED_SILENT_RETURN", rule="error_swallowing", severity="WARN", confidence="medium",
                    file=df.new_path, line=ln,
                    message="Comment-only catch block swallows errors.",
                    evidence=m.group(0).replace("\n", " ").strip()[:100],
                    remediation="Handle/log the error or add a valid waiver.",
                ))
    elif ext == ".go":
        parser_modes.add("lexical-heuristic")
        stripped = strip_comments_and_strings(df.new_text, ext)
        for pat, fid, msg in (
            (GO_EMPTY_ERR_RE, "ERROR_SWALLOWED_GO_ERR", "Empty `if err != nil {}` ignores error."),
            (GO_DISCARD_ERR_RE, "ERROR_SWALLOWED_GO_DISCARD", "`_ = err` discards error silently."),
        ):
            for m in pat.finditer(stripped):
                ln = stripped.count("\n", 0, m.start()) + 1
                if is_new_file or ln in added_line_nums:
                    findings.append(Finding(
                        id=fid, rule="error_swallowing", severity="WARN", confidence="medium",
                        file=df.new_path, line=ln, message=msg,
                        evidence=m.group(0).strip(),
                        remediation="Return, handle, or log the error explicitly.",
                    ))
    return findings


def _strip_string_literals_only(line: str, ext: str) -> str:
    """Replace quoted string literals with spaces while keeping real comments intact."""
    out: list[str] = []
    n = len(line)
    i = 0
    hash_comments = ext in {".py", ".pyi"}
    while i < n:
        ch = line[i]
        nxt = line[i + 1] if i + 1 < n else ""
        if (hash_comments and ch == "#") or (not hash_comments and ch == "/" and nxt in {"/", "*"}):
            out.append(line[i:])
            break
        if ch in {'"', "'", "`"}:
            q = ch
            out.append(" ")
            i += 1
            while i < n:
                if line[i] == "\\" and q != "`" and i + 1 < n:
                    out.append("  ")
                    i += 2
                    continue
                if line[i] == q:
                    out.append(" ")
                    i += 1
                    break
                out.append(" ")
                i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _check_suppressions(df: DiffFile) -> list[Finding]:
    if df.status == "D" or not is_code_file(df.new_path):
        return []
    ext = Path(df.new_path).suffix.lower()
    findings: list[Finding] = []
    for ln, raw_line in df.added_lines:
        # Preserve actual comments (including Rust #[allow(...)]) while blanking string literals
        line = _strip_string_literals_only(raw_line, ext)
        matched_blanket = False
        for label, pat in BLANKET_SUPPRESSION_PATTERNS:
            if pat.search(line):
                findings.append(Finding(
                    id="SUPPRESSION_BLANKET", rule="suppression_added", severity="BLOCK", confidence="high",
                    file=df.new_path, line=ln,
                    message=f"Added blanket suppression ({label}).",
                    evidence=raw_line.strip(),
                    remediation="Fix the underlying issue or use a targeted rule code with justification.",
                ))
                matched_blanket = True
                break
        if matched_blanket:
            continue
        for label, pat in TARGETED_SUPPRESSION_PATTERNS:
            if pat.search(line):
                findings.append(Finding(
                    id="SUPPRESSION_TARGETED", rule="suppression_added", severity="WARN", confidence="high",
                    file=df.new_path, line=ln,
                    message=f"Added targeted suppression ({label}).",
                    evidence=raw_line.strip(),
                    remediation="Confirm the suppression is necessary and report it to the user.",
                ))
                break
    return findings


def _iter_repo_text_files(repo_root: Path, config: dict[str, Any]) -> list[tuple[str, Path]]:
    results: list[tuple[str, Path]] = []
    for dirpath, dirnames, filenames in os.walk(repo_root):
        dirnames[:] = [d for d in sorted(dirnames) if d not in SCAN_SKIP_DIRS]
        for fname in sorted(filenames):
            full = Path(dirpath) / fname
            if os.path.islink(full):
                continue
            try:
                if full.stat().st_size > MAX_SCAN_FILE_BYTES:
                    continue
            except OSError:
                continue
            rel = normalize_posix(str(full.relative_to(repo_root)))
            if match_any_glob(rel, config.get("ignore_globs", [])):
                continue
            results.append((rel, full))
    return results


def _check_unwired_code(
    ctx: RepoContext,
    diff_files: list[DiffFile],
    config: dict[str, Any],
    strict_wiring: bool,
) -> list[Finding]:
    new_prod_files = [
        df for df in diff_files
        if df.status in {"A", "U"}
        and not df.is_binary
        and df.new_text is not None
        and is_code_file(df.new_path)
        and not is_test_file(df.new_path, config)
        and not is_entrypoint_file(df.new_path, df.new_text, config)
    ]
    modified_py_files = [
        df for df in diff_files
        if df.status in {"M", "R", "C"}
        and not df.is_binary
        and df.new_text is not None
        and Path(df.new_path).suffix.lower() == ".py"
        and not is_test_file(df.new_path, config)
    ]
    if not new_prod_files and not modified_py_files:
        return []

    repo_files = _iter_repo_text_files(ctx.repo_root, config)
    file_texts: dict[str, str] = {}
    for rel, full in repo_files:
        if is_binary_file(full):
            continue
        try:
            file_texts[rel] = read_text_utf8(full)
        except OSError:
            continue

    sev = "BLOCK" if strict_wiring else "WARN"
    findings: list[Finding] = []

    # 1. Newly added production files
    for df in new_prod_files:
        p = Path(df.new_path)
        stem = p.stem
        fname = p.name
        stem_re = re.compile(rf"\b{re.escape(stem)}\b")
        prod_refs: list[str] = []
        test_refs: list[str] = []
        for other_rel, text in file_texts.items():
            if other_rel == df.new_path:
                continue
            if fname in text or (len(stem) >= 3 and stem_re.search(text)):
                if is_test_file(other_rel, config):
                    test_refs.append(other_rel)
                else:
                    prod_refs.append(other_rel)
        if not prod_refs:
            detail = (
                f"referenced only by test file(s): {', '.join(test_refs[:3])}"
                if test_refs
                else "no references anywhere in the repository"
            )
            findings.append(Finding(
                id="UNWIRED_FILE", rule="unwired_code", severity=sev, confidence="medium",
                file=df.new_path, line=1,
                message=f"Newly added production file '{df.new_path}' appears unwired ({detail}).",
                evidence=detail,
                remediation="Wire the module into an entrypoint/caller or remove unused code.",
            ))

    # 2. Newly added top-level Python functions/classes
    for df in new_prod_files + modified_py_files:
        if Path(df.new_path).suffix.lower() != ".py" or df.new_text is None:
            continue
        new_tree = _ast_parse_safe(df.new_text)
        if new_tree is None:
            continue
        old_tree = _ast_parse_safe(df.old_text)
        old_symbols = {
            n.name for n in (old_tree.body if old_tree else [])
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        }
        all_exports = _collect_all_exports(new_tree)
        # Skip symbol noise if the entire file was already flagged as unwired
        if df in new_prod_files and any(f.file == df.new_path and f.id == "UNWIRED_FILE" for f in findings):
            continue

        for node in new_tree.body:
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            name = node.name
            if name in old_symbols:
                continue
            if name.startswith("__") and name.endswith("__"):
                continue
            if name in {"main"} or name.startswith(("test_", "Test")) or name in all_exports:
                continue
            decs = [_decorator_name(d) for d in node.decorator_list]
            if any(any(d == pref or d.startswith(pref) for pref in IGNORED_DECORATOR_PREFIXES) for d in decs):
                continue

            sym_re = re.compile(rf"\b{re.escape(name)}\b")
            # Count occurrences inside own file (excluding the def/class header line)
            own_lines = df.new_text.splitlines()
            own_hits = sum(
                1 for idx, ln in enumerate(own_lines, 1)
                if idx != node.lineno and sym_re.search(ln)
            )
            if own_hits > 0:
                continue

            prod_refs = []
            test_refs = []
            for other_rel, text in file_texts.items():
                if other_rel == df.new_path:
                    continue
                if sym_re.search(text):
                    if is_test_file(other_rel, config):
                        test_refs.append(other_rel)
                    else:
                        prod_refs.append(other_rel)
            if not prod_refs:
                detail = (
                    f"referenced only by test file(s): {', '.join(test_refs[:3])}"
                    if test_refs
                    else "no references anywhere outside its definition"
                )
                findings.append(Finding(
                    id="UNWIRED_SYMBOL", rule="unwired_code", severity=sev, confidence="medium",
                    file=df.new_path, line=node.lineno,
                    message=f"Newly added symbol '{name}' appears unwired ({detail}).",
                    evidence=detail,
                    remediation="Connect the new symbol to a caller or export it via __all__.",
                ))

    return findings


# ---------------------------------------------------------------------------
# Waiver Engine
# ---------------------------------------------------------------------------

def _validate_waiver_reason(reason: str) -> str | None:
    stripped = reason.strip()
    compact = re.sub(r"\s+", "", stripped)
    if len(compact) < 10:
        return "Waiver reason must be at least 10 non-whitespace characters."
    words = re.findall(r"[A-Za-z0-9]+", stripped.lower())
    if words and all(w in PLACEHOLDER_WAIVER_REASONS for w in words):
        return f"Waiver reason '{stripped}' is placeholder-only."
    if stripped.lower() in PLACEHOLDER_WAIVER_REASONS:
        return f"Waiver reason '{stripped}' is placeholder-only."
    return None


def _parse_cli_waivers(raw_list: list[str] | None) -> tuple[list[WaiverSpec], list[Finding]]:
    valid: list[WaiverSpec] = []
    invalid_findings: list[Finding] = []
    for raw in raw_list or []:
        parts = raw.split(":", 2)
        if len(parts) != 3 or not parts[0].strip() or not parts[1].strip():
            invalid_findings.append(Finding(
                id="INVALID_WAIVER", rule="waiver_audit", severity="BLOCK", confidence="high",
                file="<cli>", line=0,
                message="Invalid --allow format (expected <rule>:<path-or-glob>:<reason>).",
                evidence=raw,
                remediation="Pass --allow <rule>:<path-or-glob>:<reason> with a clear reason (>=10 chars).",
            ))
            continue
        rule, pattern, reason = parts[0].strip(), normalize_posix(parts[1]), parts[2].strip()
        err = _validate_waiver_reason(reason)
        if err:
            invalid_findings.append(Finding(
                id="INVALID_WAIVER", rule="waiver_audit", severity="BLOCK", confidence="high",
                file=pattern, line=0, message=err, evidence=raw,
                remediation="Provide a concrete, non-placeholder waiver reason (>=10 non-whitespace chars).",
            ))
            continue
        valid.append(WaiverSpec(rule=rule, pattern=pattern, reason=reason, source="cli"))
    return valid, invalid_findings


def _extract_inline_waivers(diff_files: list[DiffFile]) -> tuple[list[WaiverSpec], list[Finding]]:
    valid: list[WaiverSpec] = []
    invalid_findings: list[Finding] = []
    for df in diff_files:
        if df.status == "D" or not is_code_file(df.new_path):
            continue
        ext = Path(df.new_path).suffix.lower()
        for ln, raw_line in df.added_lines:
            cleaned = _strip_string_literals_only(raw_line, ext)
            m = WAIVER_INLINE_RE.search(cleaned)
            if not m:
                continue
            reason = m.group(1).strip()
            err = _validate_waiver_reason(reason)
            if err:
                invalid_findings.append(Finding(
                    id="INVALID_WAIVER", rule="waiver_audit", severity="BLOCK", confidence="high",
                    file=df.new_path, line=ln, message=err, evidence=raw_line.strip(),
                    remediation="Replace placeholder with a concrete reason (>=10 non-whitespace chars).",
                ))
                continue
            valid.append(WaiverSpec(rule="*", pattern=df.new_path, reason=reason, source="inline", file=df.new_path, line=ln))
    return valid, invalid_findings


def _apply_waivers(
    findings: list[Finding],
    waivers: list[WaiverSpec],
) -> tuple[list[Finding], list[dict[str, Any]]]:
    remaining: list[Finding] = []
    waived: list[dict[str, Any]] = []
    for f in findings:
        if f.rule == "waiver_audit":
            remaining.append(f)
            continue
        matched: WaiverSpec | None = None
        for w in waivers:
            if w.source == "inline":
                if w.file == f.file and f.line > 0 and abs(w.line - f.line) <= 1:
                    matched = w
                    break
            elif w.source == "cli":
                rule_ok = w.rule in {"*", f.rule, f.id}
                path_ok = fnmatch.fnmatch(f.file, w.pattern) or f.file == w.pattern
                if rule_ok and path_ok:
                    matched = w
                    break
        if matched is not None:
            waived.append({**f.to_dict(), "waiver_source": matched.source, "waiver_reason": matched.reason})
        else:
            remaining.append(f)
    return remaining, waived


# ---------------------------------------------------------------------------
# Audit Command
# ---------------------------------------------------------------------------

def cmd_audit(args: argparse.Namespace) -> int:
    ctx = resolve_repo_context()
    config = load_config(ctx.repo_root)
    cur_fp = compute_fingerprint(ctx, exclude_docs=args.ignore_docs_for_proof, config=config)
    base_label, diff_files = acquire_diff(ctx, args.base)

    # Filter ignored globs
    active_diffs = [
        df for df in diff_files
        if not match_any_glob(df.new_path, config.get("ignore_globs", []))
    ]

    parser_modes: set[str] = set()
    findings: list[Finding] = []

    for df in active_diffs:
        if df.is_binary:
            continue
        findings.extend(_check_test_tampering(df, config, parser_modes))
        findings.extend(_check_error_swallowing(df, parser_modes))
        findings.extend(_check_suppressions(df))

    findings.extend(_check_unwired_code(ctx, active_diffs, config, args.strict_wiring))

    # Proof freshness checks
    if args.no_proof:
        proof_status = "SKIPPED_BY_FLAG"
    else:
        receipt_path = Path(args.receipt_path).resolve() if args.receipt_path else default_receipt_path(ctx)
        if not receipt_path.is_file():
            proof_status = "MISSING"
            findings.append(Finding(
                id="PROOF_MISSING", rule="proof_freshness", severity="BLOCK", confidence="high",
                file="<git_dir>/specra-prove/latest.json", line=0,
                message="No proof receipt found.",
                evidence=str(receipt_path),
                remediation="Run `prove.py run -- <test-cmd>` before claiming work is done.",
            ))
        else:
            store = read_receipt_store(receipt_path)
            receipts = store.get("receipts", {})
            target_labels = [args.label] if args.label else sorted(receipts.keys())
            if not target_labels:
                proof_status = "MISSING"
                findings.append(Finding(
                    id="PROOF_MISSING", rule="proof_freshness", severity="BLOCK", confidence="high",
                    file="<git_dir>/specra-prove/latest.json", line=0,
                    message=f"No proof receipt recorded for label '{args.label or 'default'}'.",
                    evidence=str(receipt_path),
                    remediation="Run `prove.py run -- <test-cmd>` before auditing.",
                ))
            else:
                statuses: list[str] = []
                for lbl in target_labels:
                    rec = receipts.get(lbl)
                    if not rec:
                        statuses.append("MISSING")
                        findings.append(Finding(
                            id="PROOF_MISSING", rule="proof_freshness", severity="BLOCK", confidence="high",
                            file=f"<git_dir>/specra-prove/latest.json:{lbl}", line=0,
                            message=f"No proof receipt recorded for label '{lbl}'.",
                            evidence=str(receipt_path),
                            remediation=f"Run `prove.py run --label {lbl} -- <test-cmd>`.",
                        ))
                        continue
                    ps, pfinds = _evaluate_receipt(
                        lbl, rec, ctx, cur_fp, args.max_age_minutes, args.allow_zero_tests, args.ignore_docs_for_proof, config
                    )
                    statuses.append(ps)
                    findings.extend(pfinds)
                if "INVALID" in statuses:
                    proof_status = "INVALID"
                elif "STALE" in statuses:
                    proof_status = "STALE"
                elif "MISSING" in statuses:
                    proof_status = "MISSING"
                else:
                    proof_status = "VALID"

    # Waivers (anti-abuse checks run first)
    cli_waivers, invalid_cli = _parse_cli_waivers(args.allow)
    inline_waivers, invalid_inline = _extract_inline_waivers(active_diffs)
    findings.extend(invalid_cli)
    findings.extend(invalid_inline)
    findings, waived_findings = _apply_waivers(findings, cli_waivers + inline_waivers)

    block_count = sum(1 for f in findings if f.severity == "BLOCK")
    warn_count = sum(1 for f in findings if f.severity == "WARN")
    info_count = sum(1 for f in findings if f.severity == "INFO")

    if block_count > 0:
        overall_status = "BLOCK"
        exit_code = EXIT_FAIL
        next_action = "Fix every BLOCK finding root cause and re-run `prove.py run` then `prove.py audit`."
    elif warn_count > 0:
        overall_status = "WARN"
        exit_code = EXIT_FAIL if args.strict else EXIT_OK
        next_action = (
            "Resolve WARN findings (--strict enabled)."
            if args.strict
            else "Report every WARN and waived finding explicitly to the user."
        )
    else:
        overall_status = "PASS"
        exit_code = EXIT_OK
        next_action = (
            "Report waived findings to the user; proof and checks passed."
            if waived_findings
            else "All checks passed with fresh proof."
        )

    payload = {
        "schema_version": SCHEMA_VERSION,
        "tool": TOOL_NAME,
        "version": TOOL_VERSION,
        "repo_root": str(ctx.repo_root),
        "base_ref": base_label,
        "fingerprint": cur_fp["fingerprint"],
        "excluded_docs": cur_fp["excluded_docs"],
        "overall_status": overall_status,
        "proof_status": proof_status,
        "parser_modes": sorted(parser_modes),
        "findings": [f.to_dict() for f in findings],
        "waived_findings": waived_findings,
        "summary": {
            "block_count": block_count,
            "warn_count": warn_count,
            "info_count": info_count,
            "waived_count": len(waived_findings),
            "files_inspected": len(active_diffs),
        },
        "next_action": next_action,
    }

    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(
            f"[{overall_status}] proof={proof_status} files={len(active_diffs)} "
            f"blocks={block_count} warns={warn_count} waived={len(waived_findings)}"
        )
        for f in findings:
            loc = f"{f.file}:{f.line}" if f.line else f.file
            print(f"  [{f.severity}] {f.id} ({f.rule}) {loc} — {f.message}")
            if f.evidence:
                print(f"      evidence: {f.evidence}")
        for w in waived_findings:
            print(f"  [WAIVED] {w['id']} {w['file']}:{w['line']} — {w['waiver_reason']} ({w['waiver_source']})")
        if cur_fp["excluded_docs"]:
            print(f"Excluded docs for proof: {', '.join(cur_fp['excluded_docs'])}")
        print(f"Next Action: {next_action}")
    return exit_code


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="prove.py",
        description="Specra-Prove: deterministic offline proof-of-verification & quality-honesty guardrail.",
    )
    sub = parser.add_subparsers(dest="subcommand", required=True)

    p_run = sub.add_parser("run", help="Execute a verification command and record a proof receipt.")
    p_run.add_argument("--label", default="default", help="Receipt label (default: 'default').")
    p_run.add_argument("--timeout", type=float, default=300.0, help="Command timeout in seconds.")
    p_run.add_argument("--shell-cmd", help="Trusted shell command string (opt-in shell=True).")
    p_run.add_argument("--allow-zero-tests", action="store_true", help="Do not fail on zero-test output.")
    p_run.add_argument("--receipt-path", help="Custom receipt JSON path.")
    p_run.add_argument("--json", action="store_true", help="Emit JSON output.")
    p_run.add_argument("command", nargs=argparse.REMAINDER, help="Command argv after '--'.")

    p_audit = sub.add_parser("audit", help="Run all 6 quality-honesty rules and verify proof freshness.")
    p_audit.add_argument("--base", help="Compare against git ref (default: HEAD or UNBORN).")
    p_audit.add_argument("--label", help="Check a specific receipt label (default: all recorded labels).")
    p_audit.add_argument("--max-age-minutes", type=float, help="Maximum allowed receipt age in minutes.")
    p_audit.add_argument("--ignore-docs-for-proof", action="store_true", help="Ignore doc-only edits for proof freshness.")
    p_audit.add_argument("--allow-zero-tests", action="store_true", help="Downgrade zero-test finding to WARN.")
    p_audit.add_argument("--no-proof", action="store_true", help="Skip proof check (sets proof_status=SKIPPED_BY_FLAG).")
    p_audit.add_argument("--strict", action="store_true", help="Fail (exit 1) on WARN findings.")
    p_audit.add_argument("--strict-wiring", action="store_true", help="Escalate unwired_code findings to BLOCK.")
    p_audit.add_argument("--allow", action="append", help="Waiver: <rule>:<path-or-glob>:<reason>.")
    p_audit.add_argument("--receipt-path", help="Custom receipt JSON path.")
    p_audit.add_argument("--json", action="store_true", help="Emit JSON output.")

    p_status = sub.add_parser("status", help="Inspect stored proof receipt freshness (read-only).")
    p_status.add_argument("--label", help="Inspect a specific receipt label.")
    p_status.add_argument("--max-age-minutes", type=float, help="Maximum allowed receipt age in minutes.")
    p_status.add_argument("--ignore-docs-for-proof", action="store_true", help="Ignore doc-only edits for freshness.")
    p_status.add_argument("--receipt-path", help="Custom receipt JSON path.")
    p_status.add_argument("--json", action="store_true", help="Emit JSON output.")

    p_init = sub.add_parser("init", help="Create optional .specra/prove.json config.")
    p_init.add_argument("--force", action="store_true", help="Overwrite existing config.")
    p_init.add_argument("--json", action="store_true", help="Emit JSON output.")

    p_clean = sub.add_parser("clean", help="Remove stored proof receipts.")
    p_clean.add_argument("--receipt-path", help="Custom receipt JSON path.")
    p_clean.add_argument("--json", action="store_true", help="Emit JSON output.")

    return parser


def main(argv: list[str] | None = None) -> int:
    configure_stdio()
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else EXIT_ERROR
        return EXIT_OK if code == 0 else EXIT_ERROR

    dispatch = {
        "run": cmd_run,
        "audit": cmd_audit,
        "status": cmd_status,
        "init": cmd_init,
        "clean": cmd_clean,
    }
    try:
        return dispatch[args.subcommand](args)
    except ProveError as exc:
        if getattr(args, "json", False):
            print(json.dumps({
                "schema_version": SCHEMA_VERSION,
                "tool": TOOL_NAME,
                "version": TOOL_VERSION,
                "status": "error",
                "exit_code": EXIT_ERROR,
                "error": str(exc),
                "next_action": "Verify you are inside a valid Git repository and check CLI/config arguments.",
            }, indent=2))
        else:
            print(f"ERROR: {exc}", file=sys.stderr)
        return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main())
