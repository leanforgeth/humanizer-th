#!/usr/bin/env python3
"""Offline tests for bin/humanizer-th.mjs and validator regressions.

Every installer test runs the CLI directly with `node` against a temporary HOME and a
temporary project directory. No npx, no npm pack, no network. Tests skip when node is
missing. The validator regressions cover the Python 3.9 stdlib fallback, CRLF
frontmatter, and stated pattern-count drift.
"""

from __future__ import annotations

import ast
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
CLI = ROOT / "bin" / "humanizer-th.mjs"
SOURCE_SKILL_DIR = ROOT / "skills" / "humanizer-th"
NODE = shutil.which("node")

REPO_SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(REPO_SCRIPTS))

import validate_package  # noqa: E402

SKIP_ARTIFACTS = {"__pycache__", ".DS_Store"}


def clean_file_set(base: Path) -> set[str]:
    """Relative POSIX paths of real files, ignoring packaging artifacts."""
    return {
        p.relative_to(base).as_posix()
        for p in base.rglob("*")
        if p.is_file() and p.name != ".DS_Store" and "__pycache__" not in p.parts
    }


def lexists(path: Path) -> bool:
    """True for broken symlinks too (Path.exists() follows links and returns False)."""
    return os.path.lexists(str(path))


def symlinks_under(base: Path) -> list[Path]:
    return [p for p in base.rglob("*") if p.is_symlink()]


@unittest.skipUnless(NODE, "node is not installed")
class TestInstaller(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="humanizer-th-installer-")
        self.tmp = Path(self._tmp.name)
        self.home = self.tmp / "home"
        self.project = self.tmp / "project"
        self.home.mkdir()
        self.project.mkdir()
        self.env = {
            key: os.environ[key]
            for key in ("PATH", "TMPDIR", "SYSTEMROOT", "LANG", "LC_ALL", "TZ")
            if key in os.environ
        }
        self.env.update(
            HOME=str(self.home),
            USERPROFILE=str(self.home),
            XDG_CONFIG_HOME=str(self.home / ".config"),
            CODEX_HOME=str(self.home / ".codex"),
            CLAUDE_CONFIG_DIR=str(self.home / ".claude"),
            PYTHONDONTWRITEBYTECODE="1",
        )
        self.expected_files = clean_file_set(SOURCE_SKILL_DIR)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # helpers -------------------------------------------------------------

    def run_cli(self, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        proc = subprocess.run(
            [NODE, str(CLI), *args],
            cwd=str(self.project),
            env=self.env,
            text=True,
            capture_output=True,
            timeout=120,
        )
        if check and proc.returncode != 0:
            raise AssertionError(
                f"node {CLI.name} {' '.join(args)} exited {proc.returncode}\n"
                f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
            )
        return proc

    def assert_payload(self, installed: Path) -> None:
        self.assertTrue(installed.is_dir(), f"missing install dir: {installed}")
        self.assertFalse(installed.is_symlink(), f"expected a real copy: {installed}")
        self.assertEqual(clean_file_set(installed), self.expected_files)
        for rel in self.expected_files:
            self.assertEqual(
                (installed / rel).read_bytes(),
                (SOURCE_SKILL_DIR / rel).read_bytes(),
                f"payload differs at {rel}",
            )

    def assert_no_broken_links(self) -> None:
        for link in symlinks_under(self.home) + symlinks_under(self.project):
            self.assertTrue(
                link.resolve().exists(),
                f"broken symlink left behind: {link} -> {os.readlink(link)}",
            )

    def stray_install_dir(self) -> Path:
        """A humanizer-th-shaped folder holding a user file the package does not ship."""
        target = self.project / ".agents" / "skills" / "humanizer-th"
        target.mkdir(parents=True)
        shutil.copy2(SOURCE_SKILL_DIR / "SKILL.md", target / "SKILL.md")
        (target / "NOTES.md").write_text("my own notes\n", encoding="utf-8")
        return target

    # tests ---------------------------------------------------------------

    def test_project_install(self) -> None:
        proc = self.run_cli("--project", "--agent", "agents", "claude-code")
        canonical = self.project / ".agents" / "skills" / "humanizer-th"
        link = self.project / ".claude" / "skills" / "humanizer-th"
        self.assert_payload(canonical)
        self.assertTrue(link.is_symlink(), "claude-code target should be a symlink")
        self.assertEqual(link.resolve(), canonical.resolve())
        self.assertEqual(clean_file_set(link), self.expected_files)
        self.assertIn("Installed (project/agents, copy)", proc.stdout)
        self.assertIn("Installed (project/claude-code, symlink)", proc.stdout)
        self.assertEqual(list(self.home.iterdir()), [], "project install touched HOME")

    def test_global_install(self) -> None:
        self.run_cli("--global", "--agent", "agents")
        self.assert_payload(self.home / ".agents" / "skills" / "humanizer-th")
        self.assertEqual(list(self.project.iterdir()), [], "global install touched project")

    def test_copy_install(self) -> None:
        self.run_cli("--project", "--copy", "--agent", "agents", "claude-code")
        for base in (
            self.project / ".agents" / "skills",
            self.project / ".claude" / "skills",
        ):
            installed = base / "humanizer-th"
            self.assert_payload(installed)
            self.assertFalse(installed.is_symlink(), "--copy must not create symlinks")

    def test_dry_run_writes_nothing(self) -> None:
        proc = self.run_cli("--project", "--dry-run", "--agent", "agents", "claude-code")
        self.assertIn("[dry-run] install (project/agents, copy)", proc.stdout)
        self.assertIn("[dry-run] install (project/claude-code, link)", proc.stdout)
        self.assertEqual(list(self.project.iterdir()), [], "--dry-run modified the project")
        self.assertEqual(list(self.home.iterdir()), [], "--dry-run modified HOME")

    def test_list(self) -> None:
        proc = self.run_cli("--list")
        self.assertIn("SKILL.md", proc.stdout)
        self.assertIn("references/thai-patterns.md", proc.stdout)
        self.assertEqual(list(self.project.iterdir()), [], "--list modified the project")
        self.assertEqual(list(self.home.iterdir()), [], "--list modified HOME")

    def test_uninstall_leaves_no_broken_links(self) -> None:
        self.run_cli("--global", "--agent", "agents", "claude-code")
        canonical = self.home / ".agents" / "skills" / "humanizer-th"
        link = self.home / ".claude" / "skills" / "humanizer-th"
        self.assertTrue(link.is_symlink())
        # Remove only the canonical copy; the claude-code link points into it.
        proc = self.run_cli("--global", "--uninstall", "--agent", "agents")
        self.assertFalse(lexists(canonical))
        self.assertFalse(lexists(link), "uninstall left a dangling claude-code symlink")
        self.assertIn("Removed dangling link (global/claude-code)", proc.stdout)
        self.assert_no_broken_links()

    def test_refuses_to_clobber_stray_notes(self) -> None:
        target = self.stray_install_dir()
        proc = self.run_cli("--project", "--agent", "agents", check=False)
        self.assertEqual(proc.returncode, 1, "install must refuse and exit 1")
        self.assertIn("refusing to install", proc.stderr)
        self.assertIn("NOTES.md", proc.stderr)
        self.assertIn("--force", proc.stderr)
        self.assertEqual((target / "NOTES.md").read_text(encoding="utf-8"), "my own notes\n")
        self.assertTrue((target / "SKILL.md").is_file())
        self.assertFalse((target / "LICENSE").exists(), "refusal must not modify the folder")

    def test_force_overrides_guard(self) -> None:
        target = self.stray_install_dir()
        proc = self.run_cli("--project", "--force", "--agent", "agents")
        self.assertFalse((target / "NOTES.md").exists(), "--force should replace the folder")
        self.assert_payload(target)
        self.assertIn("Warning: --force overrides the guard", proc.stderr)

    def test_agent_equals_form(self) -> None:
        self.run_cli("--project", "--agent=agents,claude-code")
        self.assert_payload(self.project / ".agents" / "skills" / "humanizer-th")
        self.assertTrue((self.project / ".claude" / "skills" / "humanizer-th").is_symlink())

    def test_agent_equals_wildcard(self) -> None:
        self.run_cli("--global", "--copy", "--agent=*")
        for rel in (
            (".agents", "skills"),
            (".codex", "skills"),
            (".claude", "skills"),
            (".gemini", "config", "skills"),
            (".cursor", "skills"),
            (".gemini", "skills"),
            (".config", "opencode", "skills"),
        ):
            self.assert_payload(self.home.joinpath(*rel) / "humanizer-th")

    def test_uninstall_not_installed(self) -> None:
        proc = self.run_cli("--project", "--uninstall", "--agent", "agents")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("not installed:", proc.stdout)
        self.assertNotIn("Removed", proc.stdout)

    def test_uninstall_refuses_foreign_folder(self) -> None:
        target = self.project / ".claude" / "skills" / "humanizer-th"
        target.mkdir(parents=True)
        (target / "NOTES.md").write_text("keep me\n", encoding="utf-8")
        proc = self.run_cli("--project", "--uninstall", "--agent", "claude-code", check=False)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("refusing to uninstall", proc.stderr)
        self.assertEqual((target / "NOTES.md").read_text(encoding="utf-8"), "keep me\n")
        forced = self.run_cli("--project", "--uninstall", "--force", "--agent", "claude-code")
        self.assertIn("Removed (project/claude-code)", forced.stdout)
        self.assertFalse(lexists(target))

    def test_help_documents_force_and_quoted_wildcard(self) -> None:
        proc = self.run_cli("--help")
        self.assertIn("--force", proc.stdout)
        self.assertIn('--agent "*"', proc.stdout)


class TestValidatorPython39Fallback(unittest.TestCase):
    def test_fallback_exists_and_is_a_frozenset(self) -> None:
        self.assertIsInstance(validate_package.STDLIB_FALLBACK, frozenset)
        for name in ("argparse", "ast", "json", "os", "pathlib", "re", "sys", "unittest", "__future__"):
            self.assertIn(name, validate_package.STDLIB_FALLBACK)

    def test_fallback_covers_every_repo_import(self) -> None:
        local_modules = {p.stem for p in ROOT.rglob("*.py") if ".git" not in p.parts}
        for py_file in sorted(ROOT.rglob("*.py")):
            if ".git" in py_file.parts:
                continue
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                names: list[str] = []
                if isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    names = [node.module]
                for name in names:
                    top = name.split(".")[0]
                    self.assertTrue(
                        top in validate_package.STDLIB_FALLBACK or top in local_modules,
                        f"{py_file.relative_to(ROOT)} imports '{top}', missing from STDLIB_FALLBACK",
                    )


class TestValidatorFrontmatter(unittest.TestCase):
    SAMPLE = (
        "---\n"
        "name: humanizer-th\n"
        "description: >\n"
        "  Edit Thai text. Use when polishing prose.\n"
        "metadata:\n"
        "  version: 1.2.3\n"
        "---\n"
        "\n"
        "Body\n"
    )

    def test_lf_frontmatter_parses(self) -> None:
        _, meta = validate_package.parse_frontmatter(self.SAMPLE)
        self.assertEqual(meta["name"], "humanizer-th")
        self.assertEqual(meta["version"], "1.2.3")

    def test_crlf_frontmatter_parses(self) -> None:
        crlf = self.SAMPLE.replace("\n", "\r\n")
        _, meta = validate_package.parse_frontmatter(crlf)
        self.assertEqual(meta["name"], "humanizer-th")
        self.assertEqual(meta["version"], "1.2.3")
        self.assertIn("Use when", meta["description"])

    def test_missing_frontmatter_fails(self) -> None:
        with self.assertRaises(SystemExit):
            validate_package.parse_frontmatter("no frontmatter here\n")


class TestStatedPatternCounts(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="humanizer-th-counts-")
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def write(self, rel: str, text: str) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def test_matching_counts_pass(self) -> None:
        self.write("README.md", "## Overview (24 Patterns)\n")
        self.write("README.th.md", "## ภาพรวม (24 ข้อ)\n")
        self.write("tests/README.md", "ลำดับเลขแพตเทิร์น `1..24`\n")
        self.write(
            "skills/humanizer-th/references/thai-patterns.md",
            "# แค็ตตาล็อก (24 ข้อ)\n\nรูปแบบทั้ง 24 ข้อนี้\n",
        )
        validate_package.check_stated_pattern_counts(24, root=self.root)

    def test_mismatch_in_readme_fails(self) -> None:
        self.write("README.md", "## Overview (25 Patterns)\n")
        with self.assertRaises(SystemExit) as ctx:
            validate_package.check_stated_pattern_counts(24, root=self.root)
        self.assertIn("README.md", str(ctx.exception))

    def test_mismatch_in_thai_header_fails(self) -> None:
        self.write("skills/humanizer-th/references/thai-patterns.md", "# แค็ตตาล็อก (23 ข้อ)\n")
        with self.assertRaises(SystemExit) as ctx:
            validate_package.check_stated_pattern_counts(24, root=self.root)
        self.assertIn("thai-patterns.md", str(ctx.exception))

    def test_mismatch_in_tests_readme_fails(self) -> None:
        self.write("tests/README.md", "ลำดับเลขแพตเทิร์น `1..22`\n")
        with self.assertRaises(SystemExit):
            validate_package.check_stated_pattern_counts(24, root=self.root)

    def test_file_without_count_is_skipped(self) -> None:
        self.write("README.md", "No count stated here.\n")
        self.write("README.th.md", "ไม่มีตัวเลข\n")
        validate_package.check_stated_pattern_counts(24, root=self.root)

    def test_real_repo_counts_match(self) -> None:
        validate_package.check_stated_pattern_counts(24, root=ROOT)


if __name__ == "__main__":
    unittest.main()
