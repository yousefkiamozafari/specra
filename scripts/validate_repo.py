#!/usr/bin/env python3
"""Repository-wide validator and test runner for Specra."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILLS_DIR = REPO_ROOT / "skills"
MAX_SKILL_LINES = 220

VENDOR_LOCKED_COMMANDS = (
    "/ponytail",
    "/grill-me",
    "/compact",
    "/goal",
    "/teamwork",
    "/boost",
    "/learn",
    "/schedule",
    "/browser",
    "/plan",
)


def parse_frontmatter(text: str) -> tuple[dict[str, str] | None, str]:
    """Extract simple key: value YAML frontmatter from SKILL.md."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None, "Missing opening '---' YAML frontmatter delimiter."

    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break

    if end_idx is None:
        return None, "Missing closing '---' YAML frontmatter delimiter."

    data: dict[str, str] = {}
    for line in lines[1:end_idx]:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if ":" not in stripped:
            return None, f"Invalid YAML frontmatter line: '{line}'"
        key, value = stripped.split(":", 1)
        data[key.strip()] = value.strip().strip("\"'")
    return data, ""


def check_vendor_neutrality(file_path: Path) -> list[str]:
    """Return any vendor-locked slash commands found in file_path."""
    content = file_path.read_text(encoding="utf-8")
    hits: list[str] = []
    for cmd in VENDOR_LOCKED_COMMANDS:
        if re.search(rf"(?<![\w/]){re.escape(cmd)}\b", content):
            hits.append(f"{file_path.relative_to(REPO_ROOT)}: forbidden vendor command '{cmd}'")
    return hits


def check_relative_references(skill_dir: Path, content: str) -> list[str]:
    """Verify all relative markdown links and <skill_dir>/... paths exist on disk."""
    errors: list[str] = []

    for match in re.finditer(r"\[[^\]]+\]\(([^)]+)\)", content):
        target = match.group(1).strip().split("#")[0]
        if not target or target.startswith(("http://", "https://", "mailto:")):
            continue
        if not (skill_dir / target).exists():
            errors.append(
                f"{skill_dir.name}/SKILL.md: broken relative link '{target}'"
            )

    for match in re.finditer(r"<skill_dir>/([A-Za-z0-9_./-]+)", content):
        target = match.group(1).strip()
        if not (skill_dir / target).exists():
            errors.append(
                f"{skill_dir.name}/SKILL.md: missing <skill_dir> target '{target}'"
            )

    return errors


def get_latest_changelog_version() -> tuple[str | None, str]:
    """Read the latest X.Y.Z release version from CHANGELOG.md."""
    changelog = REPO_ROOT / "CHANGELOG.md"
    if not changelog.is_file():
        return None, "Missing CHANGELOG.md at repository root."
    text = changelog.read_text(encoding="utf-8")
    match = re.search(r"^##\s+\[(\d+\.\d+\.\d+)\]", text, re.MULTILINE)
    if not match:
        return None, "Could not find latest release heading '## [X.Y.Z]' in CHANGELOG.md."
    return match.group(1), ""


def check_version_consistency(expected_version: str) -> list[str]:
    """Ensure README.md and assets/*.svg do not carry stale vX.Y.Z version tags."""
    errors: list[str] = []
    targets: list[Path] = []
    readme = REPO_ROOT / "README.md"
    if readme.is_file():
        targets.append(readme)
    assets_dir = REPO_ROOT / "assets"
    if assets_dir.is_dir():
        targets.extend(sorted(assets_dir.glob("*.svg")))

    version_re = re.compile(r"\bv(\d+\.\d+\.\d+)\b")
    compare_re = re.compile(r"v\d+\.\d+\.\d+\.\.\.v\d+\.\d+\.\d+")

    for path in targets:
        text = path.read_text(encoding="utf-8")
        rel = path.relative_to(REPO_ROOT)
        for lineno, line in enumerate(text.splitlines(), 1):
            scrubbed = compare_re.sub("", line)
            for match in version_re.finditer(scrubbed):
                found = match.group(1)
                if found != expected_version:
                    errors.append(
                        f"{rel}:{lineno}: stale version 'v{found}' (expected 'v{expected_version}')"
                    )
    return errors


def validate_skill(skill_dir: Path) -> list[str]:
    """Validate a single skill directory and its SKILL.md."""
    errors: list[str] = []
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        return [f"{skill_dir.name}: missing SKILL.md"]

    text = skill_md.read_text(encoding="utf-8")
    line_count = len(text.splitlines())
    if line_count > MAX_SKILL_LINES:
        errors.append(
            f"{skill_dir.name}/SKILL.md: {line_count} lines exceeds max {MAX_SKILL_LINES}"
        )

    fm, fm_err = parse_frontmatter(text)
    if fm is None:
        errors.append(f"{skill_dir.name}/SKILL.md: {fm_err}")
    else:
        name = fm.get("name", "")
        desc = fm.get("description", "")
        if not name:
            errors.append(f"{skill_dir.name}/SKILL.md: frontmatter missing 'name'")
        else:
            if name != skill_dir.name:
                errors.append(
                    f"{skill_dir.name}/SKILL.md: name '{name}' != directory '{skill_dir.name}'"
                )
            if not name.startswith("specra-"):
                errors.append(
                    f"{skill_dir.name}/SKILL.md: name '{name}' must start with 'specra-'"
                )
            if not re.match(r"^[a-z0-9-]+$", name):
                errors.append(
                    f"{skill_dir.name}/SKILL.md: name '{name}' must be lowercase kebab-case"
                )
        if not desc:
            errors.append(f"{skill_dir.name}/SKILL.md: frontmatter missing 'description'")

    errors.extend(check_relative_references(skill_dir, text))

    for file_path in sorted(skill_dir.rglob("*")):
        if file_path.is_file() and file_path.suffix in {".md", ".py", ".yml", ".yaml"}:
            errors.extend(check_vendor_neutrality(file_path))

    return errors


def run_skill_tests() -> tuple[bool, int]:
    """Discover and run unittest suites in skills/*/tests and repo-level tests/."""
    test_dirs = sorted(SKILLS_DIR.glob("*/tests"))
    root_tests = REPO_ROOT / "tests"
    if root_tests.is_dir():
        test_dirs.append(root_tests)
    if not test_dirs:
        print("ERROR: No test directories found under skills/*/tests.", file=sys.stderr)
        return False, 0

    all_passed = True
    suites_run = 0
    for test_dir in test_dirs:
        rel = test_dir.relative_to(REPO_ROOT)
        print(f"\n=== Running tests in {rel} ===")
        res = subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", str(test_dir), "-v"],
            cwd=str(REPO_ROOT),
            check=False,
        )
        suites_run += 1
        if res.returncode != 0:
            all_passed = False

    return all_passed, suites_run


def main() -> int:
    if not SKILLS_DIR.is_dir():
        print("ERROR: skills/ directory not found.", file=sys.stderr)
        return 1

    skill_dirs = sorted(p for p in SKILLS_DIR.iterdir() if p.is_dir())
    if not skill_dirs:
        print("ERROR: No skill directories found under skills/.", file=sys.stderr)
        return 1

    errors: list[str] = []
    for skill_dir in skill_dirs:
        errors.extend(validate_skill(skill_dir))

    readme = REPO_ROOT / "README.md"
    if readme.is_file():
        errors.extend(check_vendor_neutrality(readme))
    else:
        errors.append("Missing README.md at repository root.")

    expected_version, ver_err = get_latest_changelog_version()
    if ver_err:
        errors.append(ver_err)
    elif expected_version:
        errors.extend(check_version_consistency(expected_version))

    if errors:
        print("Validation FAILED:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    print(f"OK: Validated {len(skill_dirs)} skill(s) with zero errors.")
    tests_ok, suites_run = run_skill_tests()
    if not tests_ok:
        print("\nERROR: One or more unit test suites failed.", file=sys.stderr)
        return 1

    print(f"\nOK: All {suites_run} skill test suite(s) passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
