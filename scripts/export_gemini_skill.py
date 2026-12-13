#!/usr/bin/env python3
"""Build or verify a clean deterministic Gemini Skills .zip archive for humanizer-th.

Places SKILL.md at the zip root alongside references/*.md, with fixed timestamps
and zero __pycache__, .pyc, scripts/, or dotfiles.
"""

from __future__ import annotations

import argparse
import hashlib
import io
from pathlib import Path
import re
import zipfile

ROOT = Path(__file__).resolve().parent.parent
SKILL_DIR = ROOT / "skills" / "humanizer-th"
DEFAULT_OUT = ROOT / "dist" / "humanizer-th-gemini-skill.zip"
FIXED_TIME = (2026, 1, 1, 0, 0, 0)


def collect_entries() -> list[tuple[str, Path]]:
    entries: list[tuple[str, Path]] = [
        ("SKILL.md", SKILL_DIR / "SKILL.md"),
        ("LICENSE", SKILL_DIR / "LICENSE"),
    ]
    ref_dir = SKILL_DIR / "references"
    for ref in sorted(ref_dir.glob("*.md")):
        entries.append((f"references/{ref.name}", ref))
    return entries


def build_zip_bytes() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for arcname, src in collect_entries():
            info = zipfile.ZipInfo(arcname, date_time=FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, src.read_bytes())
    return buf.getvalue()


def verify_zip_bytes(data: bytes) -> dict[str, object]:
    expected_names = [arc for arc, _ in collect_entries()]
    with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
        names = zf.namelist()
        if names != expected_names:
            raise SystemExit(f"Unexpected zip entries: {names} != {expected_names}")
        for name in names:
            if "__pycache__" in name or name.endswith(".pyc") or Path(name).name.startswith("."):
                raise SystemExit(f"Disallowed file inside Gemini zip: {name}")
        # Verify zero broken relative Markdown links inside the archive
        name_set = set(names)
        for name in names:
            text = zf.read(name).decode("utf-8")
            base = Path(name).parent
            for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", text):
                if target.startswith(("http://", "https://", "#")):
                    continue
                resolved = (base / target).as_posix()
                while resolved.startswith("./"):
                    resolved = resolved[2:]
                if resolved not in name_set:
                    raise SystemExit(f"Broken relative link in Gemini zip ({name}): {target}")

    second_run = build_zip_bytes()
    sha1 = hashlib.sha256(data).hexdigest()
    sha2 = hashlib.sha256(second_run).hexdigest()
    if sha1 != sha2:
        raise SystemExit(f"Non-deterministic Gemini zip build: {sha1} != {sha2}")

    return {"entries": expected_names, "bytes": len(data), "sha256": sha1}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify archive contents, links, and determinism in memory without writing files",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUT,
        help="Destination path for the generated .zip archive",
    )
    args = parser.parse_args(argv)

    data = build_zip_bytes()
    summary = verify_zip_bytes(data)

    if args.check:
        print(
            f"Gemini Skills zip check OK: {len(summary['entries'])} files, "
            f"{summary['bytes']} bytes, sha256={summary['sha256'][:12]}..."
        )
        return 0

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(data)
    print(
        f"Wrote {args.output}: {len(summary['entries'])} files, "
        f"{summary['bytes']} bytes, sha256={summary['sha256'][:12]}..."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
