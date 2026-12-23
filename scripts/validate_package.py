#!/usr/bin/env python3
"""Validate humanizer-th package metadata, writing-skills rules, links, and stdlib compliance."""

from __future__ import annotations

import ast
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent.parent
SKILL_DIR = ROOT / "skills" / "humanizer-th"
SKILL_MD = SKILL_DIR / "SKILL.md"
PATTERNS_MD = SKILL_DIR / "references" / "thai-patterns.md"
ALLOWED_TOP_YAML_KEYS = {"name", "description", "license", "metadata"}
FORBIDDEN_TOP_YAML_KEYS = {"allowed-tools", "version", "compatibility"}

# Python 3.10+ exposes sys.stdlib_module_names; 3.9 does not. The fallback lists every
# stdlib module the repo imports today (tarfile included) plus common safe ones.
STDLIB_FALLBACK = frozenset(
    """
    __future__ argparse ast collections contextlib copy dataclasses datetime difflib
    enum functools glob hashlib io itertools json locale math os pathlib platform random
    re shutil stat string subprocess sys tarfile tempfile textwrap time typing
    unicodedata unittest warnings zipfile
    """.split()
)

# Each entry: repo-relative file and the tolerant regexes stating the total pattern count.
# Bare "(\d+) ข้อ" / "(\d+) รูปแบบ" forms are deliberately absent: they match unrelated
# numbers. Where the count sits in a heading, the pattern is anchored to heading lines.
PATTERN_COUNT_SOURCES = (
    (
        "skills/humanizer-th/references/thai-patterns.md",
        (r"(?m)^#.*?\((\d+)\s*ข้อ\)",),
    ),
    ("README.md", (r"(?m)^#.*?\((\d+)\s+Patterns?\)",)),
    ("README.th.md", (r"(?m)^#.*?\((\d+)\s*ข้อ\)", r"รูปแบบทั้งหมด\s*(\d+)\s*ข้อ")),
    ("tests/README.md", (r"1\.\.(\d+)",)),
)


def fail(msg: str) -> None:
    raise SystemExit(f"VALIDATION FAILED: {msg}")


def parse_frontmatter(text: str) -> tuple[str, dict[str, str]]:
    # Accept both LF and CRLF line endings (Windows checkouts, .gitattributes eol=lf aside).
    m = re.match(r"\A---\r?\n(.*?)\r?\n---(?:\r?\n|\Z)", text, re.S)
    if not m:
        fail("SKILL.md must start with YAML frontmatter delimited by ---")
    fm = m.group(1).replace("\r\n", "\n")
    top_keys: list[str] = []
    for line in fm.splitlines():
        km = re.match(r"^([A-Za-z0-9_-]+):", line)
        if km:
            top_keys.append(km.group(1))
    for k in top_keys:
        if k in FORBIDDEN_TOP_YAML_KEYS:
            fail(f"Unsupported top-level YAML key in SKILL.md: {k}")
        if k not in ALLOWED_TOP_YAML_KEYS:
            fail(f"Unexpected top-level YAML key in SKILL.md: {k}")
    for req in ("name", "description"):
        if req not in top_keys:
            fail(f"Missing required YAML key in SKILL.md: {req}")

    name_m = re.search(r"(?m)^name:\s*(\S+)\s*$", fm)
    if not name_m or name_m.group(1) != "humanizer-th":
        fail("SKILL.md name must be 'humanizer-th'")

    # Support folded/block scalar or single-line description
    desc_block = re.search(r"(?m)^description:\s*[>|]-?\n((?:  .*\n)+)", fm + "\n")
    if desc_block:
        desc = " ".join(line.strip() for line in desc_block.group(1).splitlines())
    else:
        desc_line = re.search(r"(?m)^description:\s*(.+)$", fm)
        if not desc_line:
            fail("Cannot parse description in SKILL.md frontmatter")
        desc = desc_line.group(1).strip().strip("'\"")

    ver_m = re.search(r'(?m)^  version:\s*["\']?([0-9]+\.[0-9]+\.[0-9]+)["\']?\s*$', fm)
    if not ver_m:
        fail("SKILL.md must declare metadata.version as X.Y.Z")

    return fm, {"name": name_m.group(1), "description": desc, "version": ver_m.group(1)}


def check_skill_budget(text: str) -> dict[str, float | int]:
    utf8_bytes = len(text.encode("utf-8"))
    ws_words = len(text.split())
    # Count Thai base consonants & base vowels (excluding combining marks/tone marks)
    thai_base = sum(
        1 for ch in text if ("\u0e01" <= ch <= "\u0e2e") or ("\u0e40" <= ch <= "\u0e44")
    )
    latin_words = len(re.findall(r"[A-Za-z0-9_]+", text))
    effective_words = round(thai_base / 3.8 + latin_words, 1)

    if ws_words > 1400:
        fail(f"SKILL.md whitespace words ({ws_words}) exceed 1,400")
    if effective_words > 1400:
        fail(f"SKILL.md Thai-aware effective words ({effective_words}) exceed 1,400")
    if utf8_bytes > 12000:
        fail(f"SKILL.md UTF-8 size ({utf8_bytes} bytes) exceeds 12,000 bytes")
    return {"utf8_bytes": utf8_bytes, "ws_words": ws_words, "effective_words": effective_words}


def check_links_and_references(skill_text: str) -> None:
    ref_dir = SKILL_DIR / "references"
    if not ref_dir.is_dir():
        fail("Missing skills/humanizer-th/references directory")
    ref_files = sorted(p.relative_to(SKILL_DIR).as_posix() for p in ref_dir.glob("*.md"))
    if not ref_files:
        fail("No reference markdown files found in skills/humanizer-th/references/")

    links = re.findall(r"\[[^\]]+\]\(([^)]+)\)", skill_text)
    linked_refs: set[str] = set()
    for target in links:
        if target.startswith(("http://", "https://", "#")):
            continue
        if target.startswith("scripts/"):
            fail(f"Do not use Markdown hyperlink to scripts/ in SKILL.md (breaks Gemini .zip): {target}")
        resolved = (SKILL_DIR / target).resolve()
        if not resolved.is_file() or not str(resolved).startswith(str(SKILL_DIR.resolve())):
            fail(f"Broken or escaping relative link in SKILL.md: {target}")
        if target.startswith("references/"):
            linked_refs.add(target)

    missing_links = set(ref_files) - linked_refs
    if missing_links:
        fail(f"Unreferenced files in references/: {sorted(missing_links)}")

    for ref in ref_files:
        if not re.search(rf"Read \[[^\]]+\]\({re.escape(ref)}\) when ", skill_text):
            fail(f"SKILL.md must link {ref} using 'Read [...]({ref}) when ...'")

    # Check links inside references/*.md do not hyperlink to scripts/ or broken paths
    for ref_path in ref_dir.glob("*.md"):
        ref_text = ref_path.read_text(encoding="utf-8")
        for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", ref_text):
            if target.startswith(("http://", "https://", "#")):
                continue
            if "scripts/" in target:
                fail(f"Do not hyperlink scripts/ inside {ref_path.name}: {target}")
            resolved = (ref_path.parent / target).resolve()
            if not resolved.is_file():
                fail(f"Broken relative link in {ref_path.name}: {target}")


def check_patterns() -> int:
    text = PATTERNS_MD.read_text(encoding="utf-8")
    nums = [int(n) for n in re.findall(r"(?m)^### (\d+)\. ", text)]
    if not nums or nums != list(range(1, len(nums) + 1)):
        fail(f"Pattern numbers in thai-patterns.md must be contiguous 1..N; got {nums}")
    return len(nums)


def stated_pattern_counts(text: str, patterns: tuple[str, ...]) -> list[int]:
    """Return every total pattern count stated in text. No stated count means no entries."""
    counts: list[int] = []
    for pattern in patterns:
        for value in re.findall(pattern, text):
            counts.append(int(value))
    return counts


def check_stated_pattern_counts(count: int, root: Path = ROOT) -> None:
    """Fail when prose states a pattern total that differs from the actual 1..N headers."""
    for rel, patterns in PATTERN_COUNT_SOURCES:
        path = root / rel
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        stated = stated_pattern_counts(text, patterns)
        if not stated:
            continue
        wrong = sorted({value for value in stated if value != count})
        if wrong:
            fail(
                f"{rel} states {wrong} patterns but thai-patterns.md has {count} "
                f"(pattern headers must run 1..{count})"
            )


def check_manifests_and_versions(skill_meta: dict[str, str]) -> None:
    pkg = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
    claude_plugin = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    claude_mkt = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    cursor_plugin = json.loads((ROOT / ".cursor-plugin" / "plugin.json").read_text(encoding="utf-8"))
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")

    cl_ver_m = re.search(r"(?m)^## ([0-9]+\.[0-9]+\.[0-9]+)\b", changelog)
    if not cl_ver_m:
        fail("CHANGELOG.md must contain a '## X.Y.Z' heading")

    versions = {
        "SKILL.md": skill_meta["version"],
        "package.json": str(pkg.get("version", "")),
        ".claude-plugin/plugin.json": str(claude_plugin.get("version", "")),
        ".claude-plugin/marketplace.json (metadata)": str(claude_mkt.get("metadata", {}).get("version", "")),
        ".claude-plugin/marketplace.json (plugin)": str(claude_mkt.get("plugins", [{}])[0].get("version", "")),
        ".cursor-plugin/plugin.json": str(cursor_plugin.get("version", "")),
        "CHANGELOG.md": cl_ver_m.group(1),
    }
    if len(set(versions.values())) != 1:
        fail(f"Version mismatch across manifests: {versions}")

    # Ensure zero npm runtime dependencies and required bin/files fields
    if pkg.get("dependencies") or pkg.get("devDependencies"):
        fail("package.json must have zero runtime/dev dependencies")
    if pkg.get("bin", {}).get("humanizer-th") != "./bin/humanizer-th.mjs":
        fail("package.json bin.humanizer-th must point to './bin/humanizer-th.mjs'")
    if "skills/humanizer-th/**" not in pkg.get("files", []):
        fail("package.json files must include 'skills/humanizer-th/**'")

    # Prevent Claude plugin conflict (strict: false alongside plugin.json)
    for plugin_entry in claude_mkt.get("plugins", []):
        if plugin_entry.get("strict") is False:
            fail(".claude-plugin/marketplace.json must not set strict: false alongside plugin.json")

    first_sentence = skill_meta["description"].split(" Use when ")[0].strip()
    for label, d in (
        ("package.json", pkg.get("description", "")),
        (".claude-plugin/plugin.json", claude_plugin.get("description", "")),
        (".cursor-plugin/plugin.json", cursor_plugin.get("description", "")),
    ):
        if d != first_sentence:
            fail(f"{label} description must match first sentence of SKILL.md description")


def check_license() -> None:
    root_lic = (ROOT / "LICENSE").read_bytes()
    skill_lic = (SKILL_DIR / "LICENSE").read_bytes()
    if root_lic != skill_lic:
        fail("Root LICENSE and skills/humanizer-th/LICENSE must be byte-identical")
    lic_text = root_lic.decode("utf-8")
    for credit in ("MIT License", "Siqi Chen", "歸藏"):
        if credit not in lic_text:
            fail(f"LICENSE missing required credit/text: {credit}")


def check_stdlib_and_hygiene() -> None:
    # Single SKILL.md only at skills/humanizer-th/SKILL.md
    found_skills = sorted(p.relative_to(ROOT).as_posix() for p in ROOT.rglob("SKILL.md"))
    if SKILL_MD.is_symlink() or found_skills != ["skills/humanizer-th/SKILL.md"]:
        fail(f"Expected single regular SKILL.md at skills/humanizer-th/SKILL.md, found: {found_skills}")

    # No __pycache__ or .DS_Store inside repo
    bad_artifacts = [
        p.relative_to(ROOT).as_posix()
        for p in ROOT.rglob("*")
        if ".git" not in p.parts and (p.name == ".DS_Store" or "__pycache__" in p.parts or p.suffix == ".pyc")
    ]
    if bad_artifacts:
        fail(f"Clean stray artifacts from repo: {bad_artifacts}")

    # Python stdlib-only AST audit (allow local test/script sibling imports inside tests/)
    # Python 3.9 has no sys.stdlib_module_names; fall back to a curated set.
    stdlib = set(getattr(sys, "stdlib_module_names", STDLIB_FALLBACK))
    local_modules = {p.stem for p in ROOT.rglob("*.py")}
    for py_file in sorted(ROOT.rglob("*.py")):
        if ".git" in py_file.parts:
            continue
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    if top not in stdlib and top not in local_modules:
                        fail(f"Non-stdlib import '{top}' in {py_file.relative_to(ROOT)}")
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                top = node.module.split(".")[0]
                if top not in stdlib and top not in local_modules:
                    fail(f"Non-stdlib import '{top}' in {py_file.relative_to(ROOT)}")

    # Node built-in only import audit on bin/humanizer-th.mjs
    cli_path = ROOT / "bin" / "humanizer-th.mjs"
    cli_text = cli_path.read_text(encoding="utf-8")
    if not cli_text.startswith("#!/usr/bin/env node\n"):
        fail("bin/humanizer-th.mjs must start with '#!/usr/bin/env node'")
    for m in re.finditer(r'(?m)^import\s+.*?\s+from\s+["\']([^"\']+)["\']', cli_text):
        mod = m.group(1)
        if not mod.startswith("node:"):
            fail(f"bin/humanizer-th.mjs must only import Node built-ins (node:*); found {mod}")


def main() -> int:
    skill_text = SKILL_MD.read_text(encoding="utf-8")
    _, meta = parse_frontmatter(skill_text)
    if len(meta["description"]) >= 260:
        fail(f"SKILL.md description must be < 260 chars; got {len(meta['description'])}")
    if "Use when " not in meta["description"]:
        fail("SKILL.md description must contain 'Use when '")

    budget = check_skill_budget(skill_text)
    check_links_and_references(skill_text)
    pattern_count = check_patterns()
    check_stated_pattern_counts(pattern_count)
    check_manifests_and_versions(meta)
    check_license()
    check_stdlib_and_hygiene()

    print(
        f"humanizer-th v{meta['version']} valid: "
        f"desc={len(meta['description'])}c, "
        f"ws_words={budget['ws_words']}, "
        f"effective_words={budget['effective_words']}, "
        f"bytes={budget['utf8_bytes']}, "
        f"patterns={pattern_count}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
