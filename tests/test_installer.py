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

    def run_cli(
        self, *args: str, check: bool = True, env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess:
        proc = subprocess.run(
            [NODE, str(CLI), *args],
            cwd=str(self.project),
            env=env or self.env,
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

    def user_dir(self, name: str = "userdir") -> Path:
        """A directory holding user data that the installer must never touch."""
        path = self.tmp / name
        path.mkdir()
        (path / "precious.txt").write_text("do not delete\n", encoding="utf-8")
        return path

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
        self.assertIn("Removed link to removed copy (global/claude-code)", proc.stdout)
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

    def test_install_replaces_only_the_link_to_a_user_dir(self) -> None:
        user = self.user_dir()
        base = self.project / ".agents" / "skills"
        base.mkdir(parents=True)
        target = base / "humanizer-th"
        os.symlink(user, target, target_is_directory=True)
        self.run_cli("--project", "--agent", "agents")
        self.assertFalse(target.is_symlink(), "install must replace the link itself")
        self.assert_payload(target)
        self.assertEqual((user / "precious.txt").read_text(encoding="utf-8"), "do not delete\n")

    def test_uninstall_removes_only_the_link_to_a_user_dir(self) -> None:
        user = self.user_dir()
        base = self.project / ".agents" / "skills"
        base.mkdir(parents=True)
        target = base / "humanizer-th"
        os.symlink(user, target, target_is_directory=True)
        proc = self.run_cli("--project", "--uninstall", "--agent", "agents")
        self.assertFalse(lexists(target), "uninstall must remove the link itself")
        self.assertIn("Removed (project/agents)", proc.stdout)
        self.assertEqual((user / "precious.txt").read_text(encoding="utf-8"), "do not delete\n")

    def test_uninstall_keeps_foreign_link_to_unrelated_dir(self) -> None:
        self.run_cli("--project", "--agent", "agents", "claude-code")
        unrelated = self.user_dir("unrelated")
        link = self.project / ".claude" / "skills" / "humanizer-th"
        link.unlink()
        os.symlink(unrelated, link, target_is_directory=True)
        proc = self.run_cli("--project", "--uninstall", "--agent", "agents")
        self.assertTrue(link.is_symlink(), "a link to an unrelated dir must survive")
        self.assertEqual(link.resolve(), unrelated.resolve())
        self.assertEqual((unrelated / "precious.txt").read_text(encoding="utf-8"), "do not delete\n")
        self.assertNotIn("dangling link not removed", proc.stderr)

    def test_uninstall_removes_links_through_a_symlinked_path(self) -> None:
        # Repro from the review: the canonical copy is reached through a symlinked path,
        # so string comparison misses the sibling link and leaves it dangling.
        alias = self.tmp / "alias"
        os.symlink(self.home, alias, target_is_directory=True)
        canonical = self.home / ".agents" / "skills" / "humanizer-th"
        canonical.parent.mkdir(parents=True)
        shutil.copytree(SOURCE_SKILL_DIR, canonical)
        gemini_base = self.home / ".gemini" / "skills"
        gemini_base.mkdir(parents=True)
        gemini_link = gemini_base / "humanizer-th"
        os.symlink(alias / ".agents" / "skills" / "humanizer-th", gemini_link, target_is_directory=True)
        proc = self.run_cli("--global", "--uninstall", "--agent", "agents")
        self.assertFalse(lexists(canonical))
        self.assertFalse(lexists(gemini_link), "link through the alias path was not removed")
        self.assertNotIn("dangling link not removed", proc.stderr)
        self.assert_no_broken_links()

    def test_install_replaces_older_intact_install_missing_a_file(self) -> None:
        target = self.project / ".agents" / "skills" / "humanizer-th"
        shutil.copytree(SOURCE_SKILL_DIR, target)
        (target / "references" / "registers-and-voice.md").unlink()
        (target / "references" / ".DS_Store").write_bytes(b"\x00\x01")
        proc = self.run_cli("--project", "--agent", "agents")
        self.assert_payload(target)
        self.assertNotIn("--force", proc.stderr)

    def test_install_refuses_nested_symlink_and_force_keeps_outside_file(self) -> None:
        target = self.project / ".agents" / "skills" / "humanizer-th"
        shutil.copytree(SOURCE_SKILL_DIR, target)
        outside = self.tmp / "outside.txt"
        outside.write_text("outside\n", encoding="utf-8")
        os.symlink(outside, target / "linked-note.txt")
        proc = self.run_cli("--project", "--agent", "agents", check=False)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("refusing to install", proc.stderr)
        self.assertIn("linked-note.txt", proc.stderr)
        self.assertTrue((target / "linked-note.txt").is_symlink())
        self.run_cli("--project", "--agent", "agents", "--force")
        self.assert_payload(target)
        self.assertEqual(outside.read_text(encoding="utf-8"), "outside\n")

    def test_pycache_holding_extra_file_is_guarded(self) -> None:
        target = self.project / ".agents" / "skills" / "humanizer-th"
        shutil.copytree(SOURCE_SKILL_DIR, target)
        cache = target / "scripts" / "__pycache__"
        cache.mkdir()
        (cache / "notes.txt").write_text("my notes\n", encoding="utf-8")
        proc = self.run_cli("--project", "--agent", "agents", check=False)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("__pycache__/notes.txt", proc.stderr)
        self.assertEqual((cache / "notes.txt").read_text(encoding="utf-8"), "my notes\n")

    def test_pycache_bytecode_does_not_block_install(self) -> None:
        target = self.project / ".agents" / "skills" / "humanizer-th"
        shutil.copytree(SOURCE_SKILL_DIR, target)
        cache = target / "scripts" / "__pycache__"
        cache.mkdir()
        (cache / "check_structure.cpython-39.pyc").write_bytes(b"\x00\x01")
        self.run_cli("--project", "--agent", "agents")
        self.assert_payload(target)

    def test_global_requires_absolute_home(self) -> None:
        env = dict(self.env, HOME="", USERPROFILE="")
        proc = self.run_cli("--global", "--agent", "agents", check=False, env=env)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("cannot determine an absolute home directory; set HOME", proc.stderr)

    def test_relative_env_overrides_are_ignored(self) -> None:
        env = dict(
            self.env,
            XDG_CONFIG_HOME="relative/config",
            CLAUDE_CONFIG_DIR="relative/claude",
            CODEX_HOME="relative/codex",
        )
        proc = self.run_cli(
            "--global", "--copy", "--agent", "opencode", "claude-code", "codex", env=env
        )
        self.assert_payload(self.home / ".config" / "opencode" / "skills" / "humanizer-th")
        self.assert_payload(self.home / ".claude" / "skills" / "humanizer-th")
        # codex has no usable override, so it keeps the shared ~/.agents/skills location.
        self.assert_payload(self.home / ".agents" / "skills" / "humanizer-th")
        for line in (
            f"Warning: ignoring relative XDG_CONFIG_HOME=relative/config; "
            f"using {self.home / '.config'}",
            f"Warning: ignoring relative CLAUDE_CONFIG_DIR=relative/claude; "
            f"using {self.home / '.claude'}",
            f"Warning: ignoring relative CODEX_HOME=relative/codex; "
            f"using {self.home / '.agents' / 'skills'}",
        ):
            self.assertIn(line, proc.stderr)
            self.assertEqual(proc.stderr.count(line), 1, f"warning repeated: {line}")

    def test_copy_creates_no_pycache_dirs(self) -> None:
        # Copy the package so bytecode can be planted in a throwaway checkout.
        package = self.tmp / "package"
        shutil.copytree(ROOT / "bin", package / "bin")
        shutil.copytree(SOURCE_SKILL_DIR, package / "skills" / "humanizer-th")
        cache = package / "skills" / "humanizer-th" / "scripts" / "__pycache__"
        cache.mkdir()
        (cache / "check_structure.cpython-39.pyc").write_bytes(b"\x00\x01")
        proc = subprocess.run(
            [NODE, str(package / "bin" / "humanizer-th.mjs"), "--project", "--copy", "--agent", "agents"],
            cwd=str(self.project),
            env=self.env,
            text=True,
            capture_output=True,
            timeout=120,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        installed = self.project / ".agents" / "skills" / "humanizer-th"
        self.assert_payload(installed)
        self.assertFalse((installed / "scripts" / "__pycache__").exists())
        self.assertEqual([p for p in installed.rglob("__pycache__")], [])


class TestValidatorPython39Fallback(unittest.TestCase):
    def test_fallback_exists_and_is_a_frozenset(self) -> None:
        self.assertIsInstance(validate_package.STDLIB_FALLBACK, frozenset)
        for name in (
            "argparse",
            "ast",
            "contextlib",
            "copy",
            "datetime",
            "glob",
            "json",
            "locale",
            "os",
            "pathlib",
            "platform",
            "re",
            "stat",
            "sys",
            "time",
            "unittest",
            "warnings",
            "__future__",
        ):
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
        validate_package.check_stated_pattern_counts(validate_package.check_patterns(), root=ROOT)

    def test_every_doc_states_the_computed_count(self) -> None:
        count = validate_package.check_patterns()
        checked: dict[str, list[int]] = {}
        for rel, patterns in validate_package.PATTERN_COUNT_SOURCES:
            text = (ROOT / rel).read_text(encoding="utf-8")
            stated = validate_package.stated_pattern_counts(text, patterns)
            self.assertTrue(stated, f"{rel} no longer matches its pattern-count regexes")
            self.assertEqual(
                set(stated), {count}, f"{rel} matched {stated}, expected the computed {count}"
            )
            checked[rel] = sorted(set(stated))
        self.assertEqual(
            sorted(checked),
            sorted(
                [
                    "skills/humanizer-th/references/thai-patterns.md",
                    "README.md",
                    "README.th.md",
                    "tests/README.md",
                ]
            ),
            "all four docs must be checked",
        )


if __name__ == "__main__":
    unittest.main()
