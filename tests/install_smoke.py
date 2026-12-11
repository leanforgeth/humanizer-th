#!/usr/bin/env python3
"""Isolated smoke test for BOTH npx installation paths of humanizer-th:
1. npx --yes skills@1.10.1 add (global & project scopes for codex, claude-code, antigravity)
2. npm pack tarball + bin/humanizer-th.mjs (--project, --global, --copy, --dry-run, --list, --uninstall)

Never touches the user's real HOME or agent configuration directories. Makes no LLM calls.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parent.parent
SKILL_NAME = "humanizer-th"
SOURCE_SKILL_DIR = ROOT / "skills" / SKILL_NAME
CLI_PKG = "skills@1.10.1"


def list_clean_files(base: Path) -> set[Path]:
    return {
        p.relative_to(base)
        for p in base.rglob("*")
        if p.is_file() and p.name != ".DS_Store" and "__pycache__" not in p.parts
    }


def make_isolated_env(home: Path, npm_cache: Path) -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if k
        in (
            "PATH",
            "TMPDIR",
            "SYSTEMROOT",
            "HTTPS_PROXY",
            "HTTP_PROXY",
            "ALL_PROXY",
            "NO_PROXY",
            "SSL_CERT_FILE",
            "NODE_EXTRA_CA_CERTS",
        )
    }
    env.update(
        HOME=str(home),
        USERPROFILE=str(home),
        XDG_CONFIG_HOME=str(home / ".config"),
        CODEX_HOME=str(home / ".codex"),
        CLAUDE_CONFIG_DIR=str(home / ".claude"),
        npm_config_cache=str(npm_cache),
        DISABLE_TELEMETRY="1",
        DO_NOT_TRACK="1",
        CI="1",
        NODE_DISABLE_COMPILE_CACHE="1",
    )
    return env


def verify_exact_payload(installed_dir: Path, expected_files: set[Path], label: str) -> None:
    actual = list_clean_files(installed_dir)
    assert actual == expected_files, (label, installed_dir, actual ^ expected_files)
    for rel in expected_files:
        assert (installed_dir / rel).read_bytes() == (SOURCE_SKILL_DIR / rel).read_bytes(), (
            label,
            installed_dir,
            rel,
        )


def test_npx_skills_add(scratch: Path, expected_files: set[Path], local_cli: Path | None) -> None:
    runner = ["node", str(local_cli)] if local_cli else ["npx", "--yes", CLI_PKG]
    npm_cache = scratch / "npm-cache"

    for scope in ("global", "project"):
        home = scratch / f"skills-{scope}"
        home.mkdir()
        project = home / "empty-project"
        project.mkdir()

        sentinel = home / ".agents" / "skills" / "keep-me" / "SKILL.md"
        if scope == "project":
            sentinel.parent.mkdir(parents=True)
            sentinel.write_text("preserve me\n", encoding="utf-8")

        env = make_isolated_env(home, npm_cache)
        cmd = [
            *runner,
            "add",
            str(ROOT),
            "--agent",
            "codex",
            "claude-code",
            "antigravity",
            "--skill",
            SKILL_NAME,
            "--yes",
        ]
        if scope == "global":
            cmd.append("--global")

        proc = subprocess.run(
            cmd,
            cwd=project,
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=120,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"npx skills add ({scope}) failed:\n{proc.stdout}")

        for agent_label in ("Codex", "Claude Code", "Antigravity"):
            assert agent_label in proc.stdout, (scope, agent_label, proc.stdout)

        if scope == "global":
            # skills@1.10.1 places codex in ~/.agents/skills, claude-code in ~/.claude/skills,
            # and antigravity in ~/.gemini/config/skills
            for target_base in (
                home / ".agents" / "skills",
                home / ".claude" / "skills",
                home / ".gemini" / "config" / "skills",
            ):
                verify_exact_payload(target_base / SKILL_NAME, expected_files, f"skills-{scope}")
            assert not list(project.iterdir()), "Global install must not touch empty project"
        else:
            for target_base in (
                project / ".agents" / "skills",
                project / ".claude" / "skills",
            ):
                verify_exact_payload(target_base / SKILL_NAME, expected_files, f"skills-{scope}")
            assert sentinel.read_text(encoding="utf-8") == "preserve me\n"
            assert not (home / ".claude" / "skills").exists()
            assert not (home / ".gemini" / "config" / "skills").exists()

        print(f"PASS npx-skills/{scope}: exact payload & scope isolation verified", flush=True)


def test_direct_npx_tarball_cli(scratch: Path, expected_files: set[Path]) -> None:
    pack_dir = scratch / "npm-pack"
    pack_dir.mkdir()
    npm_cache = scratch / "npm-cache"
    env = make_isolated_env(scratch / "pack-home", npm_cache)

    pack_proc = subprocess.run(
        ["npm", "pack", "--pack-destination", str(pack_dir), "--json"],
        cwd=ROOT,
        env=env,
        text=True,
        capture_output=True,
        timeout=60,
    )
    if pack_proc.returncode != 0:
        raise RuntimeError(f"npm pack failed:\n{pack_proc.stdout}\n{pack_proc.stderr}")

    pack_info = json.loads(pack_proc.stdout)[0]
    tarball = pack_dir / pack_info["filename"]
    assert tarball.is_file(), f"Tarball not found: {tarball}"

    extracted = scratch / "extracted-pkg"
    extracted.mkdir()
    with tarfile.open(tarball, "r:gz") as tf:
        tf.extractall(extracted)

    cli = extracted / "package" / "bin" / "humanizer-th.mjs"
    assert cli.is_file(), "bin/humanizer-th.mjs missing from npm pack tarball"

    # Verify --list and --dry-run
    home = scratch / "cli-home"
    home.mkdir()
    project = home / "demo-project"
    project.mkdir()
    cli_env = make_isolated_env(home, npm_cache)

    list_out = subprocess.run(
        ["node", str(cli), "--list"], cwd=project, env=cli_env, text=True, capture_output=True, check=True
    )
    assert "SKILL.md" in list_out.stdout and "references/thai-patterns.md" in list_out.stdout

    dry_out = subprocess.run(
        ["node", str(cli), "--project", "--dry-run"],
        cwd=project,
        env=cli_env,
        text=True,
        capture_output=True,
        check=True,
    )
    assert "[dry-run]" in dry_out.stdout
    assert not list(project.iterdir()), "--dry-run modified project directory"

    # Project install
    subprocess.run(
        ["node", str(cli), "--project", "--agent", "agents", "claude-code"],
        cwd=project,
        env=cli_env,
        text=True,
        capture_output=True,
        check=True,
    )
    verify_exact_payload(project / ".agents" / "skills" / SKILL_NAME, expected_files, "cli-project")
    verify_exact_payload(project / ".claude" / "skills" / SKILL_NAME, expected_files, "cli-project-link")

    # Global install with --copy covering antigravity ~/.gemini/config/skills
    subprocess.run(
        ["node", str(cli), "--global", "--copy", "--agent", "agents", "claude-code", "antigravity"],
        cwd=project,
        env=cli_env,
        text=True,
        capture_output=True,
        check=True,
    )
    for target_base in (
        home / ".agents" / "skills",
        home / ".claude" / "skills",
        home / ".gemini" / "config" / "skills",
    ):
        verify_exact_payload(target_base / SKILL_NAME, expected_files, "cli-global-copy")

    # Uninstall global and confirm removal
    subprocess.run(
        ["node", str(cli), "--global", "--uninstall", "--agent", "agents", "claude-code", "antigravity"],
        cwd=project,
        env=cli_env,
        text=True,
        capture_output=True,
        check=True,
    )
    for target_base in (
        home / ".agents" / "skills",
        home / ".claude" / "skills",
        home / ".gemini" / "config" / "skills",
    ):
        assert not (target_base / SKILL_NAME).exists(), f"Uninstall left {target_base / SKILL_NAME}"

    print("PASS direct-npx-cli: npm pack tarball + project/global/copy/dry-run/uninstall verified", flush=True)


def main(local_cli: Path | None = None) -> int:
    expected_files = list_clean_files(SOURCE_SKILL_DIR)
    assert Path("SKILL.md") in expected_files
    with tempfile.TemporaryDirectory(prefix="humanizer-th-smoke-") as tmp:
        scratch = Path(tmp)
        test_npx_skills_add(scratch, expected_files, local_cli)
        test_direct_npx_tarball_cli(scratch, expected_files)
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, help="Existing skills CLI entrypoint for offline runs")
    args = parser.parse_args()
    if args.cli and not args.cli.is_file():
        parser.error("--cli must point to an existing file")
    raise SystemExit(main(args.cli.resolve() if args.cli else None))
