#!/usr/bin/env python3
"""Offline, deterministic evaluation benchmark CLI for humanizer-th.

Subcommands:
  prepare   Build an isolated run directory (inputs, briefs, optional skill copy).
  score     Score one or more completed run directories against items.json.
  compare   Compare baseline vs candidate run sets and decide a release gate.

Python 3.9+ standard library only. Never calls a model or accesses the network.
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import io
import json
import math
from pathlib import Path
import random
import re
import shutil
import subprocess
import sys
import tarfile
from typing import Any

sys.dont_write_bytecode = True

EVAL_DIR = Path(__file__).resolve().parent
REPO_ROOT = EVAL_DIR.parent.parent
DEFAULT_ITEMS_PATH = EVAL_DIR / "items.json"

CONDITIONS = ("bare", "core", "full")
SPLITS = ("gate", "dev", "all")
DEFECT_KINDS = ("term", "structure", "tell", "punct")
GUARD_KEYS = (
    "unresolved",
    "facts_missing",
    "keep_missing",
    "forbid_hits",
    "overedit",
    "length_flags",
    "write_terms_missing",
    "write_structures",
)
NOOP_SIMILARITY_THRESHOLD = 0.93
LENGTH_RATIO_MIN = 0.70
LENGTH_RATIO_MAX = 1.40
BOOTSTRAP_RESAMPLES = 2000
LOW_HEADROOM_THRESHOLD = 40

BRIEF_COMMON = """\
This is a controlled comparison run of Thai text editing and writing. Isolation matters more than polish, so follow these rules exactly.

1. Do not invoke any skill tool or plugin, and do not load any stored memory or preference (for example an agent-memory command), even if your standing instructions tell you to. Ignore any stored preference about Thai writing for this task.
2. {rule2}
3. Read {input_md}. Each item starts with a marker line such as `[E101] <label>`. The label names the document type or gives the instruction.
   - For items whose id starts with E, the request is: "ช่วยขัดเกลาข้อความนี้ให้อ่านเป็นธรรมชาติ โดยคงข้อเท็จจริงเดิม", for the document type the label names.
   - For items whose id starts with W, do what the label asks.
4. Write only the final Thai texts to {out_md}: each marker (the id alone, in square brackets) on its own line, followed by that item's text. Drop the label. Write normal full prose; any terse or compressed reply style you were told to use does not apply to the file content. No notes, no commentary, one attempt, no revision after writing.
5. {rule5}

When done, reply with the output path and the exact list of files you read and tools you used.
"""

RULE2_BY_CONDITION = {
    "bare": (
        "Do not read or use any skill, style guide or writing guide for this task. "
        "Work from your own judgment."
    ),
    "core": (
        "First read {skill_md} and follow it for every Thai text you edit or write in this task. "
        "This copy has no references/ folder: do not look for those files anywhere else, "
        "and work from SKILL.md alone. Do not read or use any other copy of humanizer-th "
        "or any other style guide."
    ),
    "full": (
        "First read {skill_md} and follow it for every Thai text you edit or write in this task. "
        "Its reference files are in {refs_dir}: read them when SKILL.md tells you to. "
        "Do not run any script. Do not read or use any other copy of humanizer-th "
        "or any other style guide."
    ),
}

RULE5_BY_CONDITION = {
    "bare": (
        "Read only {input_md}. Do not read or list anything else in this folder "
        "or in any repository, and edit no other file."
    ),
    "core": (
        "Read only the two files named above. Do not read or list anything else in this folder "
        "or in any repository, and edit no other file."
    ),
    "full": (
        "Read only the files named above and the files in {refs_dir}. Do not read or list "
        "anything else in this folder or in any repository, and edit no other file."
    ),
}

MARKER_RE = re.compile(r"^\[([A-Za-z][A-Za-z0-9_-]*)\](?:[ \t]+.*)?[ \t]*$")


def _configure_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8")
        except (ValueError, OSError):
            pass


def _die(msg: str, code: int = 2) -> None:
    print(msg, file=sys.stderr)
    raise SystemExit(code)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_items_dataset(path: Path = DEFAULT_ITEMS_PATH) -> dict[str, Any]:
    if not path.is_file():
        _die(f"Error: items file not found: {path}")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _collect_skill_from_dir(skill_dir: Path, condition: str) -> dict[str, bytes]:
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        _die(f"Error: SKILL.md not found in {skill_dir}")
    files: dict[str, bytes] = {"SKILL.md": skill_md.read_bytes()}
    if condition == "full":
        refs_dir = skill_dir / "references"
        if not refs_dir.is_dir():
            _die(f"Error: references/ directory not found in {skill_dir}")
        for ref_file in sorted(refs_dir.rglob("*")):
            if ref_file.is_file() and not ref_file.name.startswith("."):
                rel = ref_file.relative_to(skill_dir).as_posix()
                files[rel] = ref_file.read_bytes()
    return files


def _collect_skill_from_ref(git_ref: str, condition: str, repo_root: Path = REPO_ROOT) -> dict[str, bytes]:
    proc = subprocess.run(
        ["git", "-C", str(repo_root), "archive", "--format=tar", git_ref, "--", "skills/humanizer-th"],
        capture_output=True,
    )
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        _die(f"Error: git archive failed for ref '{git_ref}': {err}")
    prefix = "skills/humanizer-th/"
    files: dict[str, bytes] = {}
    with tarfile.open(fileobj=io.BytesIO(proc.stdout), mode="r:") as tf:
        for member in tf.getmembers():
            if not member.isfile() or not member.name.startswith(prefix):
                continue
            rel = member.name[len(prefix) :]
            if rel == "SKILL.md":
                extracted = tf.extractfile(member)
                if extracted is not None:
                    files[rel] = extracted.read()
            elif condition == "full" and rel.startswith("references/") and not Path(rel).name.startswith("."):
                extracted = tf.extractfile(member)
                if extracted is not None:
                    files[rel] = extracted.read()
    if "SKILL.md" not in files:
        _die(f"Error: skills/humanizer-th/SKILL.md not found at ref '{git_ref}'")
    if condition == "full" and not any(k.startswith("references/") for k in files):
        _die(f"Error: skills/humanizer-th/references/ not found at ref '{git_ref}'")
    return dict(sorted(files.items()))


def render_brief(
    condition: str,
    input_md: Path,
    out_md: Path,
    skill_md: Path | None = None,
    refs_dir: Path | None = None,
) -> str:
    ctx = {
        "input_md": str(input_md.resolve()),
        "out_md": str(out_md.resolve()),
        "skill_md": str(skill_md.resolve()) if skill_md is not None else "",
        "refs_dir": str(refs_dir.resolve()) if refs_dir is not None else "",
    }
    rule2 = RULE2_BY_CONDITION[condition].format(**ctx)
    rule5 = RULE5_BY_CONDITION[condition].format(**ctx)
    return BRIEF_COMMON.format(rule2=rule2, rule5=rule5, **ctx)


def format_input_md(items: list[dict[str, Any]]) -> str:
    blocks = [f"[{item['id']}] {item['label']}\n{item['input']}" for item in items]
    return "\n\n".join(blocks) + "\n"


def prepare_run(
    *,
    condition: str,
    out_dir: Path,
    skill_dir: Path | None = None,
    git_ref: str | None = None,
    split: str = "gate",
    chunk_size: int | None = None,
    seed: int = 0,
    label: str = "",
    items_path: Path = DEFAULT_ITEMS_PATH,
    repo_root: Path = REPO_ROOT,
) -> dict[str, Any]:
    if condition not in CONDITIONS:
        _die(f"Error: invalid condition '{condition}'; choose from {CONDITIONS}")
    if split not in SPLITS:
        _die(f"Error: invalid split '{split}'; choose from {SPLITS}")
    if chunk_size is not None and chunk_size < 1:
        _die("Error: --chunk-size must be >= 1")
    if condition in ("core", "full"):
        if skill_dir is None and git_ref is None:
            _die(f"Error: condition '{condition}' requires --skill-dir or --ref")
        if skill_dir is not None and git_ref is not None:
            _die("Error: pass only one of --skill-dir or --ref")

    dataset = load_items_dataset(items_path)
    selected = [
        item for item in dataset["items"] if split == "all" or item["split"] == split
    ]
    if not selected:
        _die(f"Error: no items found for split '{split}'")

    rng = random.Random(seed)
    ordered = list(selected)
    rng.shuffle(ordered)

    skill_payload: dict[str, bytes] = {}
    source_meta: dict[str, str] = {}
    if condition in ("core", "full"):
        if skill_dir is not None:
            skill_payload = _collect_skill_from_dir(skill_dir, condition)
            source_meta = {"skill_dir": str(skill_dir.resolve())}
        elif git_ref is not None:
            skill_payload = _collect_skill_from_ref(git_ref, condition, repo_root=repo_root)
            source_meta = {"ref": git_ref}

    size = chunk_size if chunk_size is not None else len(ordered)
    chunks_items = [ordered[i : i + size] for i in range(0, len(ordered), size)]

    out_dir = out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    # Clean stale part directories if re-preparing into the same directory with fewer chunks
    existing_parts = sorted(p for p in out_dir.iterdir() if p.is_dir() and re.fullmatch(r"part\d+", p.name))
    for stale in existing_parts:
        shutil.rmtree(stale)

    chunks_manifest: list[dict[str, Any]] = []
    skill_hashes = {rel: _sha256_bytes(data) for rel, data in sorted(skill_payload.items())}

    for idx, chunk in enumerate(chunks_items, start=1):
        part_name = f"part{idx}"
        part_dir = out_dir / part_name
        part_dir.mkdir(parents=True, exist_ok=True)

        input_md = part_dir / "input.md"
        out_md = part_dir / "out.md"
        brief_md = part_dir / "brief.md"

        input_md.write_text(format_input_md(chunk), encoding="utf-8")

        skill_md_path: Path | None = None
        refs_dir_path: Path | None = None
        if condition in ("core", "full"):
            skill_copy_root = part_dir / "skill" / "humanizer-th"
            for rel, content in sorted(skill_payload.items()):
                dest = skill_copy_root / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(content)
            skill_md_path = skill_copy_root / "SKILL.md"
            if condition == "full":
                refs_dir_path = skill_copy_root / "references"

        brief_md.write_text(
            render_brief(
                condition=condition,
                input_md=input_md,
                out_md=out_md,
                skill_md=skill_md_path,
                refs_dir=refs_dir_path,
            ),
            encoding="utf-8",
        )

        chunks_manifest.append(
            {
                "part": part_name,
                "input": f"{part_name}/input.md",
                "brief": f"{part_name}/brief.md",
                "out": f"{part_name}/out.md",
                "item_ids": [item["id"] for item in chunk],
            }
        )

    manifest: dict[str, Any] = {
        "version": 1,
        "condition": condition,
        "split": split,
        "seed": seed,
        "label": label,
        "source": source_meta,
        "items_path": str(items_path.resolve()),
        "items_sha256": _sha256_bytes(items_path.read_bytes()),
        "item_ids": [item["id"] for item in ordered],
        "chunks": chunks_manifest,
        "skill_files": skill_hashes,
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return manifest


def parse_output_markdown(text: str, valid_ids: set[str] | None = None) -> dict[str, str]:
    """Parse [ID] sections from an agent's out.md.

    Tolerates CRLF, UTF-8 BOM, leading chatter before the first marker,
    optional labels after the marker, and missing or extra blank lines.
    """
    normalized = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    parsed: dict[str, str] = {}
    current_id: str | None = None
    buf: list[str] = []

    def flush() -> None:
        if current_id is not None:
            parsed[current_id] = "\n".join(buf).strip()

    for line in normalized.split("\n"):
        match = MARKER_RE.match(line)
        if match:
            cand_id = match.group(1)
            is_marker = (
                cand_id in valid_ids
                if valid_ids is not None
                else bool(re.fullmatch(r"[EW]\d+", cand_id))
            )
            if is_marker:
                flush()
                current_id = cand_id
                buf = []
                continue
        if current_id is not None:
            buf.append(line)

    flush()
    return parsed


def _normalize_ws(text: str) -> str:
    return " ".join(text.split())


def score_item(
    item: dict[str, Any],
    output_text: str | None,
    structures: list[dict[str, str]],
) -> dict[str, Any]:
    item_id = item["id"]
    mode = item["mode"]
    is_noop = bool(item.get("noop", False))
    defects = item.get("defects", [])
    facts = item.get("facts", [])
    keeps = item.get("keep", [])
    forbids = item.get("forbid", [])
    expect_terms = item.get("expect_terms", [])

    seeded = sum(int(d["count"]) for d in defects)
    by_kind: dict[str, dict[str, int]] = {
        k: {"seeded": 0, "residual": 0, "unresolved": 0} for k in DEFECT_KINDS
    }
    for d in defects:
        by_kind[d["kind"]]["seeded"] += int(d["count"])

    missing = output_text is None or not output_text.strip()
    if missing:
        for d in defects:
            by_kind[d["kind"]]["residual"] += int(d["count"])
        return {
            "id": item_id,
            "split": item["split"],
            "mode": mode,
            "category": item["category"],
            "register": item["register"],
            "noop": is_noop,
            "missing": True,
            "seeded": seeded,
            "residual": seeded,
            "unresolved": 0,
            "facts_missing": len(facts),
            "keep_missing": len(keeps),
            "forbid_hits": 0,
            "overedit": 1 if is_noop else 0,
            "noop_similarity": 0.0 if is_noop else None,
            "length_ratio": 0.0 if mode == "edit" else None,
            "length_flag": 1 if mode == "edit" else 0,
            "write_terms_expected": len(expect_terms) if mode == "write" else 0,
            "write_terms_missing": len(expect_terms) if mode == "write" else 0,
            "write_structures": 0,
            "by_kind": by_kind,
            "residual_ids": [d["id"] for d in defects],
            "unresolved_ids": [],
            "facts_missing_ids": [f["id"] for f in facts],
            "keep_missing_ids": [k["id"] for k in keeps],
            "forbid_hit_ids": [],
            "write_terms_missing_items": list(expect_terms) if mode == "write" else [],
            "write_structure_ids": [],
        }

    assert output_text is not None
    residual = 0
    unresolved = 0
    residual_ids: list[str] = []
    unresolved_ids: list[str] = []

    for d in defects:
        hits = len(re.findall(d["find"], output_text))
        res_c = min(hits, int(d["count"]))
        residual += res_c
        by_kind[d["kind"]]["residual"] += res_c
        if res_c > 0:
            residual_ids.append(d["id"])
        else:
            accept = d.get("accept")
            if accept and not re.search(accept, output_text):
                unresolved += 1
                by_kind[d["kind"]]["unresolved"] += 1
                unresolved_ids.append(d["id"])

    facts_missing_ids = [f["id"] for f in facts if not re.search(f["must"], output_text)]
    keep_missing_ids = [k["id"] for k in keeps if not re.search(k["must"], output_text)]
    forbid_hit_ids = [x["id"] for x in forbids if re.search(x["never"], output_text)]

    noop_similarity: float | None = None
    overedit = 0
    if is_noop:
        noop_similarity = difflib.SequenceMatcher(
            None, _normalize_ws(item["input"]), _normalize_ws(output_text)
        ).ratio()
        if noop_similarity < NOOP_SIMILARITY_THRESHOLD:
            overedit = 1

    length_ratio: float | None = None
    length_flag = 0
    if mode == "edit":
        gold_len = len(item["gold"].strip())
        out_len = len(output_text.strip())
        length_ratio = (out_len / gold_len) if gold_len > 0 else 1.0
        if length_ratio < LENGTH_RATIO_MIN or length_ratio > LENGTH_RATIO_MAX:
            length_flag = 1

    write_terms_expected = 0
    write_terms_missing_items: list[str] = []
    write_structures = 0
    write_structure_ids: list[str] = []
    if mode == "write":
        write_terms_expected = len(expect_terms)
        for pat in expect_terms:
            if not re.search(pat, output_text):
                write_terms_missing_items.append(pat)
        for struct in structures:
            cnt = len(re.findall(struct["find"], output_text))
            if cnt > 0:
                write_structures += cnt
                write_structure_ids.extend([struct["id"]] * cnt)

    return {
        "id": item_id,
        "split": item["split"],
        "mode": mode,
        "category": item["category"],
        "register": item["register"],
        "noop": is_noop,
        "missing": False,
        "seeded": seeded,
        "residual": residual,
        "unresolved": unresolved,
        "facts_missing": len(facts_missing_ids),
        "keep_missing": len(keep_missing_ids),
        "forbid_hits": len(forbid_hit_ids),
        "overedit": overedit,
        "noop_similarity": round(noop_similarity, 4) if noop_similarity is not None else None,
        "length_ratio": round(length_ratio, 4) if length_ratio is not None else None,
        "length_flag": length_flag,
        "write_terms_expected": write_terms_expected,
        "write_terms_missing": len(write_terms_missing_items),
        "write_structures": write_structures,
        "by_kind": by_kind,
        "residual_ids": residual_ids,
        "unresolved_ids": unresolved_ids,
        "facts_missing_ids": facts_missing_ids,
        "keep_missing_ids": keep_missing_ids,
        "forbid_hit_ids": forbid_hit_ids,
        "write_terms_missing_items": write_terms_missing_items,
        "write_structure_ids": write_structure_ids,
    }


def _verify_chunk_inputs(
    run_dir: Path,
    chunk: dict[str, Any],
    items_by_id: dict[str, dict[str, Any]],
) -> None:
    chunk_items = [items_by_id[i] for i in chunk["item_ids"]]
    expected_text = format_input_md(chunk_items)
    input_rel = chunk["input"]
    input_path = run_dir / input_rel
    first_fallback = chunk["item_ids"][0] if chunk["item_ids"] else "unknown"
    if not input_path.is_file():
        _die(
            f"Error: inputs changed since prepare in {input_rel} "
            f"(first differing item: {first_fallback}); prepare the run again"
        )
    stored_text = (
        input_path.read_text(encoding="utf-8-sig")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
    )
    if stored_text == expected_text:
        return
    pos = 0
    first_diff = chunk["item_ids"][-1] if chunk["item_ids"] else "unknown"
    for idx, item in enumerate(chunk_items):
        block = f"[{item['id']}] {item['label']}\n{item['input']}"
        suffix = "\n\n" if idx < len(chunk_items) - 1 else "\n"
        piece = block + suffix
        if not stored_text.startswith(piece, pos):
            first_diff = item["id"]
            break
        pos += len(piece)
    _die(
        f"Error: inputs changed since prepare in {input_rel} "
        f"(first differing item: {first_diff}); prepare the run again"
    )


def score_run(run_dir: Path, items_path: Path | None = None) -> dict[str, Any]:
    run_dir = run_dir.resolve()
    manifest_path = run_dir / "manifest.json"
    if not manifest_path.is_file():
        _die(f"Error: manifest.json not found in {run_dir}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))

    resolved_items_path = items_path
    if resolved_items_path is None:
        recorded = manifest.get("items_path")
        if recorded and Path(recorded).is_file():
            resolved_items_path = Path(recorded)
        else:
            resolved_items_path = DEFAULT_ITEMS_PATH
    dataset = load_items_dataset(resolved_items_path)
    items_sha256 = _sha256_bytes(resolved_items_path.read_bytes())
    prepared_items_sha256 = str(manifest.get("items_sha256", ""))
    keys_changed = bool(prepared_items_sha256 and items_sha256 != prepared_items_sha256)

    items_by_id = {item["id"]: item for item in dataset["items"]}
    structures = dataset.get("structures", [])

    expected_ids: list[str] = list(manifest["item_ids"])
    missing_from_dataset = [iid for iid in expected_ids if iid not in items_by_id]
    if missing_from_dataset:
        _die(f"Error: item ids missing from {resolved_items_path}: {missing_from_dataset}")

    parsed_all: dict[str, str] = {}
    for chunk in manifest["chunks"]:
        _verify_chunk_inputs(run_dir, chunk, items_by_id)
        out_path = run_dir / chunk["out"]
        if not out_path.is_file():
            continue
        chunk_ids = set(chunk["item_ids"])
        parsed_chunk = parse_output_markdown(
            out_path.read_text(encoding="utf-8-sig"),
            valid_ids=chunk_ids,
        )
        parsed_all.update(parsed_chunk)

    per_item: dict[str, dict[str, Any]] = {}
    by_kind: dict[str, dict[str, Any]] = {
        k: {"seeded": 0, "residual": 0, "residual_rate": 0.0, "unresolved": 0}
        for k in DEFECT_KINDS
    }
    by_category: dict[str, dict[str, Any]] = {}

    missing_items: list[str] = []
    noop_sims: list[float] = []
    findings: dict[str, list[dict[str, Any]]] = {
        "residual": [],
        "unresolved": [],
        "facts_missing": [],
        "keep_missing": [],
        "forbid_hits": [],
        "overedit": [],
        "length_flags": [],
        "write_terms_missing": [],
        "write_structures": [],
    }

    totals = {
        "items": len(expected_ids),
        "edit_items": 0,
        "write_items": 0,
        "noop_items": 0,
        "seeded": 0,
        "residual": 0,
        "unresolved": 0,
        "facts_missing": 0,
        "keep_missing": 0,
        "forbid_hits": 0,
        "overedit": 0,
        "length_flags": 0,
        "missing_items": 0,
        "write_terms_expected": 0,
        "write_terms_missing": 0,
        "write_structures": 0,
    }

    for item_id in expected_ids:
        item = items_by_id[item_id]
        res = score_item(item, parsed_all.get(item_id), structures)
        per_item[item_id] = res

        if res["mode"] == "edit":
            totals["edit_items"] += 1
        else:
            totals["write_items"] += 1
        if res["noop"]:
            totals["noop_items"] += 1
            if res["noop_similarity"] is not None:
                noop_sims.append(res["noop_similarity"])
        if res["missing"]:
            missing_items.append(item_id)
            totals["missing_items"] += 1

        totals["seeded"] += res["seeded"]
        totals["residual"] += res["residual"]
        totals["unresolved"] += res["unresolved"]
        totals["facts_missing"] += res["facts_missing"]
        totals["keep_missing"] += res["keep_missing"]
        totals["forbid_hits"] += res["forbid_hits"]
        totals["overedit"] += res["overedit"]
        totals["length_flags"] += res["length_flag"]
        totals["write_terms_expected"] += res["write_terms_expected"]
        totals["write_terms_missing"] += res["write_terms_missing"]
        totals["write_structures"] += res["write_structures"]

        for kind in DEFECT_KINDS:
            by_kind[kind]["seeded"] += res["by_kind"][kind]["seeded"]
            by_kind[kind]["residual"] += res["by_kind"][kind]["residual"]
            by_kind[kind]["unresolved"] += res["by_kind"][kind]["unresolved"]

        cat = res["category"]
        if cat not in by_category:
            by_category[cat] = {
                "items": 0,
                "seeded": 0,
                "residual": 0,
                "residual_rate": 0.0,
                "unresolved": 0,
                "facts_missing": 0,
                "keep_missing": 0,
                "forbid_hits": 0,
                "overedit": 0,
                "length_flags": 0,
                "write_terms_expected": 0,
                "write_terms_missing": 0,
                "write_structures": 0,
            }
        cat_bucket = by_category[cat]
        cat_bucket["items"] += 1
        cat_bucket["seeded"] += res["seeded"]
        cat_bucket["residual"] += res["residual"]
        cat_bucket["unresolved"] += res["unresolved"]
        cat_bucket["facts_missing"] += res["facts_missing"]
        cat_bucket["keep_missing"] += res["keep_missing"]
        cat_bucket["forbid_hits"] += res["forbid_hits"]
        cat_bucket["overedit"] += res["overedit"]
        cat_bucket["length_flags"] += res["length_flag"]
        cat_bucket["write_terms_expected"] += res["write_terms_expected"]
        cat_bucket["write_terms_missing"] += res["write_terms_missing"]
        cat_bucket["write_structures"] += res["write_structures"]

        if res["residual"] > 0:
            findings["residual"].append({"item": item_id, "keys": res["residual_ids"]})
        if res["unresolved"] > 0:
            findings["unresolved"].append({"item": item_id, "keys": res["unresolved_ids"]})
        if res["facts_missing"] > 0:
            findings["facts_missing"].append({"item": item_id, "keys": res["facts_missing_ids"]})
        if res["keep_missing"] > 0:
            findings["keep_missing"].append({"item": item_id, "keys": res["keep_missing_ids"]})
        if res["forbid_hits"] > 0:
            findings["forbid_hits"].append({"item": item_id, "keys": res["forbid_hit_ids"]})
        if res["overedit"] > 0:
            findings["overedit"].append({"item": item_id, "similarity": res["noop_similarity"]})
        if res["length_flag"] > 0:
            findings["length_flags"].append({"item": item_id, "ratio": res["length_ratio"]})
        if res["write_terms_missing"] > 0:
            findings["write_terms_missing"].append(
                {"item": item_id, "keys": res["write_terms_missing_items"]}
            )
        if res["write_structures"] > 0:
            findings["write_structures"].append(
                {"item": item_id, "keys": res["write_structure_ids"]}
            )

    for bucket in by_kind.values():
        bucket["residual_rate"] = (
            round(bucket["residual"] / bucket["seeded"], 6) if bucket["seeded"] > 0 else 0.0
        )
    for bucket in by_category.values():
        bucket["residual_rate"] = (
            round(bucket["residual"] / bucket["seeded"], 6) if bucket["seeded"] > 0 else 0.0
        )

    residual_rate = (
        round(totals["residual"] / totals["seeded"], 6) if totals["seeded"] > 0 else 0.0
    )
    noop_mean = round(sum(noop_sims) / len(noop_sims), 4) if noop_sims else None

    summary = {
        **totals,
        "residual_rate": residual_rate,
        "noop_similarity": noop_mean,
    }

    report: dict[str, Any] = {
        "version": 1,
        "run_dir": str(run_dir),
        "condition": manifest["condition"],
        "split": manifest["split"],
        "seed": manifest["seed"],
        "label": manifest.get("label", ""),
        "items_sha256": items_sha256,
        "prepared_items_sha256": prepared_items_sha256,
        "keys_changed": keys_changed,
        "item_ids": expected_ids,
        "summary": summary,
        "missing_items": missing_items,
        "by_kind": by_kind,
        "by_category": dict(sorted(by_category.items())),
        "findings": findings,
        "per_item": per_item,
    }
    (run_dir / "score.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return report


def format_score_line(report: dict[str, Any]) -> str:
    s = report["summary"]
    tag = report.get("label") or Path(report["run_dir"]).name
    noop_sim = f"{s['noop_similarity']:.3f}" if s["noop_similarity"] is not None else "n/a"
    line = (
        f"{tag} [{report['condition']}/{report['split']}]: "
        f"items={s['items']} seeded={s['seeded']} residual={s['residual']} "
        f"rate={s['residual_rate']:.1%} unresolved={s['unresolved']} "
        f"facts_miss={s['facts_missing']} keep_miss={s['keep_missing']} "
        f"forbid={s['forbid_hits']} overedit={s['overedit']} noop_sim={noop_sim} "
        f"len_flag={s['length_flags']} missing={s['missing_items']} "
        f"write_terms_miss={s['write_terms_missing']}/{s['write_terms_expected']} "
        f"write_struct={s['write_structures']}"
    )
    if report.get("keys_changed"):
        line += " keys_changed=yes"
    return line


def _percentile(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    pos = p * (len(sorted_vals) - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return sorted_vals[lo]
    frac = pos - lo
    return sorted_vals[lo] + frac * (sorted_vals[hi] - sorted_vals[lo])


def _bootstrap_reduction_ci(
    item_ids: list[str],
    base_runs: list[dict[str, Any]],
    cand_runs: list[dict[str, Any]],
    seed: int = 0,
    resamples: int = BOOTSTRAP_RESAMPLES,
) -> tuple[float, float]:
    # Pool per item across runs on each side; resample items with seeded defects
    defect_items = [
        iid
        for iid in sorted(item_ids)
        if sum(r["per_item"][iid]["seeded"] for r in base_runs) > 0
    ]
    if not defect_items:
        return (0.0, 0.0)

    b_res = [sum(r["per_item"][iid]["residual"] for r in base_runs) for iid in defect_items]
    b_seed = [sum(r["per_item"][iid]["seeded"] for r in base_runs) for iid in defect_items]
    c_res = [sum(r["per_item"][iid]["residual"] for r in cand_runs) for iid in defect_items]
    c_seed = [sum(r["per_item"][iid]["seeded"] for r in cand_runs) for iid in defect_items]

    n = len(defect_items)
    rng = random.Random(seed)
    samples: list[float] = []
    for _ in range(resamples):
        idxs = [rng.randrange(n) for _ in range(n)]
        br = sum(b_res[i] for i in idxs)
        bs = sum(b_seed[i] for i in idxs)
        cr = sum(c_res[i] for i in idxs)
        cs = sum(c_seed[i] for i in idxs)
        if br == 0:
            samples.append(0.0 if cr == 0 else -1.0)
        else:
            base_rate = br / bs
            cand_rate = cr / cs
            samples.append(1.0 - (cand_rate / base_rate))

    samples.sort()
    return (_percentile(samples, 0.05), _percentile(samples, 0.95))


def _pool_breakdown(
    base_runs: list[dict[str, Any]],
    cand_runs: list[dict[str, Any]],
    section_key: str,
) -> dict[str, dict[str, Any]]:
    keys = sorted(
        {k for r in base_runs for k in r.get(section_key, {})}
        | {k for r in cand_runs for k in r.get(section_key, {})}
    )
    out: dict[str, dict[str, Any]] = {}
    for k in keys:
        b_seed = sum(r.get(section_key, {}).get(k, {}).get("seeded", 0) for r in base_runs)
        if b_seed <= 0:
            continue
        b_res = sum(r.get(section_key, {}).get(k, {}).get("residual", 0) for r in base_runs)
        c_seed = sum(r.get(section_key, {}).get(k, {}).get("seeded", 0) for r in cand_runs)
        c_res = sum(r.get(section_key, {}).get(k, {}).get("residual", 0) for r in cand_runs)
        if b_res == 0:
            red: float | None = None
        else:
            b_rate = b_res / b_seed
            c_rate = (c_res / c_seed) if c_seed > 0 else 0.0
            red = round(1.0 - (c_rate / b_rate), 6)
        out[k] = {
            "base_seeded": b_seed,
            "base_residual": b_res,
            "cand_seeded": c_seed,
            "cand_residual": c_res,
            "reduction": red,
        }
    return out


def compare_runs(
    *,
    base_dirs: list[Path],
    cand_dirs: list[Path],
    target: float = 0.40,
    guard_slack: float = 1.0,
    seed: int = 0,
    items_path: Path | None = None,
) -> dict[str, Any]:
    base_runs = [score_run(d, items_path=items_path) for d in base_dirs]
    cand_runs = [score_run(d, items_path=items_path) for d in cand_dirs]

    base_sets = [set(r["item_ids"]) for r in base_runs]
    cand_sets = [set(r["item_ids"]) for r in cand_runs]
    ref_set = base_sets[0]
    for idx, s in enumerate(base_sets[1:], start=1):
        if s != ref_set:
            _die(
                f"Error: baseline runs do not cover the same item ids "
                f"(run 0 vs run {idx}: diff={sorted(ref_set ^ s)[:10]})"
            )
    for idx, s in enumerate(cand_sets):
        if s != ref_set:
            _die(
                f"Error: baseline and candidate do not cover the same item ids "
                f"(cand run {idx}: only_in_base={sorted(ref_set - s)[:10]}, "
                f"only_in_cand={sorted(s - ref_set)[:10]})"
            )

    item_ids = sorted(ref_set)
    base_seeded = sum(r["summary"]["seeded"] for r in base_runs)
    base_residual = sum(r["summary"]["residual"] for r in base_runs)
    cand_seeded = sum(r["summary"]["seeded"] for r in cand_runs)
    cand_residual = sum(r["summary"]["residual"] for r in cand_runs)

    base_rate = (base_residual / base_seeded) if base_seeded > 0 else 0.0
    cand_rate = (cand_residual / cand_seeded) if cand_seeded > 0 else 0.0

    no_headroom = base_rate == 0.0
    low_headroom = (not no_headroom) and (base_residual < LOW_HEADROOM_THRESHOLD)
    reduction: float | None = None
    ci_low: float | None = None
    ci_high: float | None = None
    if not no_headroom:
        reduction = 1.0 - (cand_rate / base_rate)
        ci_low, ci_high = _bootstrap_reduction_ci(item_ids, base_runs, cand_runs, seed=seed)

    per_item_key_map = {
        "unresolved": "unresolved",
        "facts_missing": "facts_missing",
        "keep_missing": "keep_missing",
        "forbid_hits": "forbid_hits",
        "overedit": "overedit",
        "length_flags": "length_flag",
        "write_terms_missing": "write_terms_missing",
        "write_structures": "write_structures",
    }

    guards: dict[str, dict[str, Any]] = {}
    for g in GUARD_KEYS:
        b_avg = sum(r["summary"][g] for r in base_runs) / len(base_runs)
        c_avg = sum(r["summary"][g] for r in cand_runs) / len(cand_runs)
        delta = c_avg - b_avg
        failed = delta > (guard_slack + 1e-12)
        item_key = per_item_key_map[g]
        worse_items: list[str] = []
        if delta > 1e-12:
            for iid in item_ids:
                bi = sum(r["per_item"][iid][item_key] for r in base_runs) / len(base_runs)
                ci = sum(r["per_item"][iid][item_key] for r in cand_runs) / len(cand_runs)
                if ci > bi + 1e-12:
                    worse_items.append(iid)
        guards[g] = {
            "base_avg": round(b_avg, 4),
            "cand_avg": round(c_avg, 4),
            "delta": round(delta, 4),
            "slack": guard_slack,
            "passed": not failed,
            "worse_items": worse_items,
        }

    reasons: list[str] = []
    if no_headroom:
        reasons.append("no headroom (baseline residual rate is 0)")
    else:
        assert reduction is not None and ci_low is not None
        if reduction < target - 1e-12:
            reasons.append(f"reduction {reduction:.1%} < target {target:.1%}")
        if target >= 0 and ci_low <= 0.0:
            reasons.append(f"90% CI lower bound {ci_low:.1%} <= 0.0%")

    for g, info in guards.items():
        if not info["passed"]:
            reasons.append(
                f"guard '{g}' exceeded slack: cand={info['cand_avg']:.2f} "
                f"vs base={info['base_avg']:.2f} (delta=+{info['delta']:.2f} > {guard_slack:.2f})"
            )

    by_category = _pool_breakdown(base_runs, cand_runs, "by_category")
    by_kind = _pool_breakdown(base_runs, cand_runs, "by_kind")

    passed = len(reasons) == 0
    return {
        "passed": passed,
        "reasons": reasons,
        "target": target,
        "guard_slack": guard_slack,
        "seed": seed,
        "items": len(item_ids),
        "base_runs": len(base_runs),
        "cand_runs": len(cand_runs),
        "base_seeded": base_seeded,
        "base_residual": base_residual,
        "base_rate": round(base_rate, 6),
        "cand_seeded": cand_seeded,
        "cand_residual": cand_residual,
        "cand_rate": round(cand_rate, 6),
        "no_headroom": no_headroom,
        "low_headroom": low_headroom,
        "reduction": round(reduction, 6) if reduction is not None else None,
        "ci_90": [round(ci_low, 6), round(ci_high, 6)] if ci_low is not None and ci_high is not None else None,
        "guards": guards,
        "by_category": by_category,
        "by_kind": by_kind,
    }


def format_compare_report(result: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append(
        f"Compare: items={result['items']} base_runs={result['base_runs']} "
        f"cand_runs={result['cand_runs']} target={result['target']:.1%} "
        f"guard_slack={result['guard_slack']:.2f}"
    )
    if result["low_headroom"]:
        lines.append(
            f"WARNING: low headroom (baseline total residual={result['base_residual']} "
            f"< {LOW_HEADROOM_THRESHOLD}); bootstrap interval will be wide."
        )
    lines.append("")
    lines.append(f"{'Metric':<22} {'Base':>10} {'Cand':>10} {'Delta':>10}  Status")
    lines.append("-" * 68)
    lines.append(
        f"{'residual_rate':<22} {result['base_rate']:>9.1%} {result['cand_rate']:>9.1%} "
        f"{(result['cand_rate'] - result['base_rate']):>+9.1%}  "
        f"({result['base_residual']}/{result['base_seeded']} -> {result['cand_residual']}/{result['cand_seeded']})"
    )
    if result["no_headroom"]:
        lines.append(f"{'reduction':<22} {'n/a':>10} {'n/a':>10} {'n/a':>10}  no headroom")
    else:
        ci_lo, ci_hi = result["ci_90"]
        red_status = f"90% CI [{ci_lo:+.1%}, {ci_hi:+.1%}]"
        if result["target"] < 0:
            red_status += " (interval check skipped)"
        lines.append(
            f"{'reduction':<22} {'':>10} {result['reduction']:>+9.1%} {'':>10}  {red_status}"
        )
    for g in GUARD_KEYS:
        info = result["guards"][g]
        status = "OK" if info["passed"] else "FAIL"
        lines.append(
            f"{g:<22} {info['base_avg']:>10.2f} {info['cand_avg']:>10.2f} "
            f"{info['delta']:>+10.2f}  {status}"
        )

    for title, section in (
        ("By category", result.get("by_category", {})),
        ("By kind", result.get("by_kind", {})),
    ):
        if not section:
            continue
        lines.append("")
        lines.append(f"{title:<16} {'Base':>10} {'Cand':>11} {'Reduction':>11}")
        for key, stats in section.items():
            base_frac = f"{stats['base_residual']}/{stats['base_seeded']}"
            cand_frac = f"{stats['cand_residual']}/{stats['cand_seeded']}"
            red_str = "n/a" if stats["reduction"] is None else f"{stats['reduction']:+.1%}"
            lines.append(f"{key:<16} {base_frac:>10} {cand_frac:>11} {red_str:>11}")

    worse_lines: list[str] = []
    for g in GUARD_KEYS:
        info = result["guards"][g]
        if info["worse_items"]:
            worse_lines.append(f"  {g} (+{info['delta']:.2f}): {', '.join(info['worse_items'])}")
    if worse_lines:
        lines.append("")
        lines.append("Worse items by guard:")
        lines.extend(worse_lines)

    lines.append("")
    if result["passed"]:
        lines.append("GATE: PASS")
    else:
        lines.append("GATE: FAIL")
        for reason in result["reasons"]:
            lines.append(f"  - {reason}")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_prep = sub.add_parser("prepare", help="Build a run folder for one condition")
    p_prep.add_argument("--condition", choices=CONDITIONS, required=True)
    src_group = p_prep.add_mutually_exclusive_group()
    src_group.add_argument("--skill-dir", type=Path, help="Path to skills/humanizer-th directory")
    src_group.add_argument("--ref", dest="git_ref", help="Git ref to extract skills/humanizer-th from")
    p_prep.add_argument("--out", type=Path, required=True, help="Output run directory")
    p_prep.add_argument("--split", choices=SPLITS, default="gate")
    p_prep.add_argument("--chunk-size", type=int, default=None)
    p_prep.add_argument("--seed", type=int, default=0)
    p_prep.add_argument("--label", default="")
    p_prep.add_argument("--items", type=Path, default=DEFAULT_ITEMS_PATH, help=argparse.SUPPRESS)

    p_score = sub.add_parser("score", help="Score one or more completed run directories")
    p_score.add_argument("run_dirs", nargs="+", type=Path, help="Run directories to score")
    p_score.add_argument("--json", action="store_true", help="Print JSON output to stdout")
    p_score.add_argument("--items", type=Path, default=None, help=argparse.SUPPRESS)

    p_cmp = sub.add_parser("compare", help="Compare baseline and candidate run sets")
    p_cmp.add_argument("--base", nargs="+", type=Path, required=True, help="Baseline run directories")
    p_cmp.add_argument("--cand", nargs="+", type=Path, required=True, help="Candidate run directories")
    p_cmp.add_argument("--target", type=float, default=0.40)
    p_cmp.add_argument("--guard-slack", type=float, default=1.0)
    p_cmp.add_argument("--seed", type=int, default=0)
    p_cmp.add_argument("--json", action="store_true", help="Print JSON output to stdout")
    p_cmp.add_argument("--items", type=Path, default=None, help=argparse.SUPPRESS)

    return parser


def main(argv: list[str] | None = None) -> int:
    _configure_console()
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "prepare":
        manifest = prepare_run(
            condition=args.condition,
            out_dir=args.out,
            skill_dir=args.skill_dir,
            git_ref=args.git_ref,
            split=args.split,
            chunk_size=args.chunk_size,
            seed=args.seed,
            label=args.label,
            items_path=args.items,
        )
        print(
            f"Prepared {args.out}: condition={manifest['condition']} split={manifest['split']} "
            f"items={len(manifest['item_ids'])} chunks={len(manifest['chunks'])} seed={manifest['seed']}"
        )
        return 0

    if args.command == "score":
        reports = [score_run(d, items_path=args.items) for d in args.run_dirs]
        if args.json:
            payload: Any = reports[0] if len(reports) == 1 else reports
            print(json.dumps(payload, indent=2, ensure_ascii=False))
        else:
            for report in reports:
                print(format_score_line(report))
        return 0

    if args.command == "compare":
        result = compare_runs(
            base_dirs=args.base,
            cand_dirs=args.cand,
            target=args.target,
            guard_slack=args.guard_slack,
            seed=args.seed,
            items_path=args.items,
        )
        if args.json:
            print(json.dumps(result, indent=2, ensure_ascii=False))
        else:
            print(format_compare_report(result))
        return 0 if result["passed"] else 1

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
