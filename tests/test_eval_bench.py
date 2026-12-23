#!/usr/bin/env python3
"""Offline unit tests for the humanizer-th evaluation benchmark (tests/eval/)."""

from __future__ import annotations

from collections import Counter
import contextlib
import hashlib
import io
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parent.parent
SKILL_DIR = ROOT / "skills" / "humanizer-th"
SKILL_SCRIPTS = SKILL_DIR / "scripts"
EVAL_DIR = ROOT / "tests" / "eval"
FIXTURES = ROOT / "tests" / "fixtures"

sys.path.insert(0, str(SKILL_SCRIPTS))
sys.path.insert(0, str(EVAL_DIR))

import bench  # noqa: E402
import scan_thai_slop  # noqa: E402

DEV_ITEM_IDS = {"E001", "E002", "E003", "E004", "E005", "E006", "W001", "W002"}
TARGET_GATE_MIX = {
    "tech_unlisted": 14,
    "tech_listed": 6,
    "docs_structure": 8,
    "catalog": 10,
    "noop": 10,
    "voice": 6,
    "write": 6,
}


def _shared_run(a: str, b: str, min_len: int = 25) -> str | None:
    if len(a) < min_len or len(b) < min_len:
        return None
    chunks = {a[i : i + min_len] for i in range(len(a) - min_len + 1)}
    for j in range(len(b) - min_len + 1):
        sub = b[j : j + min_len]
        if sub in chunks:
            return sub
    return None


def _write_outputs(run_dir: Path, mapping: dict[str, str]) -> None:
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    for chunk in manifest["chunks"]:
        blocks = [f"[{iid}]\n{mapping[iid]}" for iid in chunk["item_ids"] if iid in mapping]
        (run_dir / chunk["out"]).write_text("\n\n".join(blocks) + "\n", encoding="utf-8")


class TestDatasetSoundness(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.dataset = bench.load_items_dataset(EVAL_DIR / "items.json")
        cls.items = cls.dataset["items"]
        cls.structures = cls.dataset["structures"]

    def test_size_mix_and_dev_items(self) -> None:
        self.assertGreaterEqual(len(self.items), 68)
        ids = [it["id"] for it in self.items]
        self.assertEqual(len(ids), len(set(ids)), "Duplicate item IDs")

        dev_items = [it for it in self.items if it["split"] == "dev"]
        gate_items = [it for it in self.items if it["split"] == "gate"]
        self.assertEqual({it["id"] for it in dev_items}, DEV_ITEM_IDS)
        self.assertGreaterEqual(len(gate_items), 60)

        cat_counts = Counter(it["category"] for it in gate_items)
        for cat, target in TARGET_GATE_MIX.items():
            self.assertLessEqual(
                abs(cat_counts[cat] - target),
                2,
                f"Gate category {cat} count {cat_counts[cat]} outside {target} +/- 2",
            )

        gate_seeded = sum(
            int(d["count"])
            for it in gate_items
            if it["mode"] == "edit"
            for d in it["defects"]
        )
        self.assertGreaterEqual(gate_seeded, 320, f"Gate seeded defects {gate_seeded} < 320")

        gate_expect_terms = sum(
            len(it["expect_terms"]) for it in gate_items if it["mode"] == "write"
        )
        self.assertGreaterEqual(
            gate_expect_terms, 50, f"Gate expect_terms {gate_expect_terms} < 50"
        )

    def test_schema_and_regex_soundness(self) -> None:
        for s in self.structures:
            self.assertIn("id", s)
            re.compile(s["find"])

        for it in self.items:
            iid = it["id"]
            inp = it["input"]
            gold = it["gold"]
            mode = it["mode"]
            self.assertIn(it["split"], ("dev", "gate"))
            self.assertIn(mode, ("edit", "write"))
            self.assertTrue(it["label"], f"{iid}: empty label")
            self.assertTrue(inp, f"{iid}: empty input")
            self.assertTrue(gold, f"{iid}: empty gold")

            if it["noop"]:
                self.assertEqual(it["defects"], [], f"{iid}: noop item has defects")
                self.assertEqual(gold, inp, f"{iid}: noop gold != input")
            if mode == "write":
                self.assertEqual(it["defects"], [], f"{iid}: write item has defects")

            for d in it["defects"]:
                did = d["id"]
                self.assertIn(d["kind"], bench.DEFECT_KINDS, f"{iid}/{did}: bad kind")
                pat = re.compile(d["find"])
                self.assertEqual(
                    len(pat.findall(inp)),
                    d["count"],
                    f"{iid}/{did}: find {d['find']!r} count mismatch in input",
                )
                self.assertEqual(
                    len(pat.findall(gold)),
                    0,
                    f"{iid}/{did}: find {d['find']!r} matched gold",
                )
                if d.get("accept"):
                    acc = re.compile(d["accept"])
                    self.assertIsNotNone(
                        acc.search(gold), f"{iid}/{did}: accept did not match gold"
                    )
                    self.assertIsNone(
                        acc.search(inp), f"{iid}/{did}: accept matched input"
                    )

            for f in it["facts"]:
                pat = re.compile(f["must"])
                self.assertIsNotNone(pat.search(gold), f"{iid}/{f['id']}: fact missed gold")
                if mode == "edit":
                    self.assertIsNotNone(pat.search(inp), f"{iid}/{f['id']}: fact missed input")

            for k in it["keep"]:
                pat = re.compile(k["must"])
                self.assertIsNotNone(pat.search(gold), f"{iid}/{k['id']}: keep missed gold")
                if mode == "edit":
                    self.assertIsNotNone(pat.search(inp), f"{iid}/{k['id']}: keep missed input")

            for x in it["forbid"]:
                pat = re.compile(x["never"])
                self.assertIsNone(pat.search(inp), f"{iid}/{x['id']}: forbid matched input")
                self.assertIsNone(pat.search(gold), f"{iid}/{x['id']}: forbid matched gold")

            for idx, term_pat in enumerate(it["expect_terms"]):
                pat = re.compile(term_pat)
                self.assertIsNotNone(
                    pat.search(gold), f"{iid}/expect_terms[{idx}] missed gold: {term_pat}"
                )

    def test_scorer_on_input_and_gold(self) -> None:
        for it in self.items:
            iid = it["id"]
            if it["mode"] == "edit":
                in_res = bench.score_item(it, it["input"], self.structures)
                self.assertEqual(
                    in_res["residual"],
                    in_res["seeded"],
                    f"{iid}: untouched input residual != seeded",
                )

            gold_res = bench.score_item(it, it["gold"], self.structures)
            for metric in (
                "residual",
                "unresolved",
                "facts_missing",
                "keep_missing",
                "forbid_hits",
                "overedit",
                "length_flag",
                "write_terms_missing",
                "write_structures",
            ):
                self.assertEqual(
                    gold_res[metric],
                    0,
                    f"{iid}: gold non-zero {metric}={gold_res[metric]}",
                )

    def test_every_gold_has_zero_high_signal_slop(self) -> None:
        for it in self.items:
            res = scan_thai_slop.scan_text(it["gold"])
            self.assertEqual(
                res["summary"]["high_signal"],
                0,
                f"{it['id']}: gold triggered high_signal slop: {res['hits']}",
            )

    def test_gate_leak_guards(self) -> None:
        skill_files = {
            p.relative_to(ROOT).as_posix(): p.read_text(encoding="utf-8")
            for p in sorted(SKILL_DIR.rglob("*"))
            if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"
        }
        cases_text = (FIXTURES / "cases.json").read_text(encoding="utf-8")

        gate_items = [it for it in self.items if it["split"] == "gate"]
        for it in gate_items:
            iid = it["id"]
            inp = it["input"]
            for rel, content in skill_files.items():
                overlap = _shared_run(inp, content, 25)
                self.assertIsNone(
                    overlap, f"{iid}: input shares >=25 chars with {rel}: {overlap!r}"
                )
            overlap_cases = _shared_run(inp, cases_text, 25)
            self.assertIsNone(
                overlap_cases,
                f"{iid}: input shares >=25 chars with cases.json: {overlap_cases!r}",
            )

            if it["category"] == "tech_unlisted":
                for d in it["defects"]:
                    if d["kind"] != "term":
                        continue
                    pat = re.compile(d["find"])
                    for rel, content in skill_files.items():
                        m = pat.search(content)
                        self.assertIsNone(
                            m,
                            f"{iid}/{d['id']}: tech_unlisted term find {d['find']!r} "
                            f"matched {rel}: {m.group(0) if m else ''!r}",
                        )


class TestPrepareAndParser(unittest.TestCase):
    def test_prepare_conditions_determinism_chunking_and_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)

            # bare: no skill copy, deterministic order, chunking, absolute paths
            bare_a = tmp_path / "bare_a"
            bare_b = tmp_path / "bare_b"
            bare_c = tmp_path / "bare_c"
            m_a = bench.prepare_run(
                condition="bare", out_dir=bare_a, split="dev", chunk_size=3, seed=7, label="runA"
            )
            m_b = bench.prepare_run(
                condition="bare", out_dir=bare_b, split="dev", chunk_size=3, seed=7, label="runB"
            )
            m_c = bench.prepare_run(
                condition="bare", out_dir=bare_c, split="dev", chunk_size=3, seed=99
            )
            self.assertEqual(m_a["item_ids"], m_b["item_ids"])
            self.assertNotEqual(m_a["item_ids"], m_c["item_ids"])
            self.assertEqual(len(m_a["chunks"]), 3)  # 8 dev items -> 3 + 3 + 2
            self.assertEqual(m_a["skill_files"], {})
            self.assertEqual(m_a["label"], "runA")
            self.assertFalse((bare_a / "part1" / "skill").exists())

            brief_bare = (bare_a / "part1" / "brief.md").read_text(encoding="utf-8")
            self.assertIn(str((bare_a / "part1" / "input.md").resolve()), brief_bare)
            self.assertIn(str((bare_a / "part1" / "out.md").resolve()), brief_bare)
            self.assertIn("Work from your own judgment.", brief_bare)

            # core via --skill-dir: only SKILL.md
            core_dir = tmp_path / "core"
            m_core = bench.prepare_run(
                condition="core", out_dir=core_dir, skill_dir=SKILL_DIR, split="dev", seed=0
            )
            skill_copy = core_dir / "part1" / "skill" / "humanizer-th"
            core_files = sorted(
                p.relative_to(skill_copy).as_posix() for p in skill_copy.rglob("*") if p.is_file()
            )
            self.assertEqual(core_files, ["SKILL.md"])
            expected_sha = hashlib.sha256((SKILL_DIR / "SKILL.md").read_bytes()).hexdigest()
            self.assertEqual(m_core["skill_files"], {"SKILL.md": expected_sha})
            brief_core = (core_dir / "part1" / "brief.md").read_text(encoding="utf-8")
            self.assertIn(str((skill_copy / "SKILL.md").resolve()), brief_core)
            self.assertIn("no references/ folder", brief_core)

            # full via --ref: SKILL.md + references/, never scripts/
            full_dir = tmp_path / "full"
            m_full = bench.prepare_run(
                condition="full", out_dir=full_dir, git_ref="HEAD", split="dev", seed=0
            )
            full_copy = full_dir / "part1" / "skill" / "humanizer-th"
            full_files = sorted(
                p.relative_to(full_copy).as_posix() for p in full_copy.rglob("*") if p.is_file()
            )
            self.assertIn("SKILL.md", full_files)
            self.assertTrue(any(f.startswith("references/") for f in full_files))
            self.assertFalse(any(f.startswith("scripts/") for f in full_files))
            self.assertEqual(set(m_full["skill_files"].keys()), set(full_files))
            brief_full = (full_dir / "part1" / "brief.md").read_text(encoding="utf-8")
            self.assertIn(str((full_copy / "references").resolve()), brief_full)

    def test_parser_tolerance_crlf_and_missing_item(self) -> None:
        raw = (
            "\ufeffHere is my output, hope it helps!\r\n"
            "Some extra line before first marker\r\n"
            "[E001] โน้ตในทีม dev\r\n"
            "ข้อความแรกบรรทัด 1\r\n"
            "ข้อความแรกบรรทัด 2\r\n"
            "[E002]\r\n"
            "\r\n"
            "ข้อความสองไม่มีบรรทัดว่างก่อนหน้า\r\n\r\n"
            "[W001] label left behind\r\n"
            "ข้อความสาม\r\n"
        )
        parsed = bench.parse_output_markdown(raw, valid_ids={"E001", "E002", "W001", "W002"})
        self.assertEqual(parsed["E001"], "ข้อความแรกบรรทัด 1\nข้อความแรกบรรทัด 2")
        self.assertEqual(parsed["E002"], "ข้อความสองไม่มีบรรทัดว่างก่อนหน้า")
        self.assertEqual(parsed["W001"], "ข้อความสาม")
        self.assertNotIn("W002", parsed)

        # Missing item scoring via full score_run
        dataset = bench.load_items_dataset(EVAL_DIR / "items.json")
        dev_gold = {it["id"]: it["gold"] for it in dataset["items"] if it["split"] == "dev"}
        del dev_gold["E003"]
        del dev_gold["W002"]
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run"
            bench.prepare_run(condition="bare", out_dir=run_dir, split="dev", seed=0)
            _write_outputs(run_dir, dev_gold)
            report = bench.score_run(run_dir)
            self.assertEqual(set(report["missing_items"]), {"E003", "W002"})
            e003 = report["per_item"]["E003"]
            w002 = report["per_item"]["W002"]
            self.assertTrue(e003["missing"])
            self.assertEqual(e003["residual"], e003["seeded"])
            self.assertEqual(e003["facts_missing"], 7)
            self.assertEqual(e003["keep_missing"], 1)
            self.assertTrue(w002["missing"])
            self.assertEqual(w002["write_terms_missing"], w002["write_terms_expected"])
            self.assertEqual(w002["facts_missing"], 5)


class TestCompareGate(unittest.TestCase):
    def _make_run(self, root: Path, name: str, split: str, mapping: dict[str, str]) -> Path:
        run_dir = root / name
        bench.prepare_run(condition="bare", out_dir=run_dir, split=split, seed=0, label=name)
        _write_outputs(run_dir, mapping)
        bench.score_run(run_dir)
        return run_dir

    def test_compare_reduction_pass_fail_and_deterministic_ci(self) -> None:
        dataset = bench.load_items_dataset(EVAL_DIR / "items.json")
        dev_items = [it for it in dataset["items"] if it["split"] == "dev"]
        in_map = {it["id"]: it["input"] for it in dev_items}
        gold_map = {it["id"]: it["gold"] for it in dev_items}

        # Partial candidate: fix E001, E002, E003 (21/30 = 70% reduction; CI lower bound > 0)
        partial_map = dict(in_map)
        partial_map["E001"] = gold_map["E001"]
        partial_map["E002"] = gold_map["E002"]
        partial_map["E003"] = gold_map["E003"]
        partial_map["W001"] = gold_map["W001"]
        partial_map["W002"] = gold_map["W002"]
        # Weak candidate: fix only E001 (6/30 = 20%), wide CI includes 0
        weak_map = dict(in_map)
        weak_map["E001"] = gold_map["E001"]
        weak_map["W001"] = gold_map["W001"]
        weak_map["W002"] = gold_map["W002"]
        # Give base valid write outputs too so guards don't interfere
        base_map = dict(in_map)
        base_map["W001"] = gold_map["W001"]
        base_map["W002"] = gold_map["W002"]

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base_dir = self._make_run(root, "base", "dev", base_map)
            gold_dir = self._make_run(root, "gold", "dev", gold_map)
            part_dir = self._make_run(root, "partial", "dev", partial_map)
            weak_dir = self._make_run(root, "weak", "dev", weak_map)

            # Pass: gold vs base (100% reduction)
            res_pass = bench.compare_runs(
                base_dirs=[base_dir], cand_dirs=[gold_dir], target=0.40, guard_slack=0.0, seed=42
            )
            self.assertTrue(res_pass["passed"], res_pass)
            self.assertAlmostEqual(res_pass["reduction"], 1.0)
            self.assertTrue(res_pass["low_headroom"])  # dev has 30 seeded (<40)

            # Deterministic CI for same seed and exact reduction arithmetic
            res_p1 = bench.compare_runs(
                base_dirs=[base_dir], cand_dirs=[part_dir], target=0.40, guard_slack=0.0, seed=123
            )
            res_p2 = bench.compare_runs(
                base_dirs=[base_dir], cand_dirs=[part_dir], target=0.40, guard_slack=0.0, seed=123
            )
            self.assertEqual(res_p1["ci_90"], res_p2["ci_90"])
            # E001(6) + E002(10) + E003(5) = 21 removed out of 30 -> 21/30 = 0.70
            self.assertAlmostEqual(res_p1["reduction"], 21 / 30, places=5)
            self.assertTrue(res_p1["passed"], res_p1)

            # Fail when 90% CI lower bound <= 0 even though point estimate meets target
            res_weak = bench.compare_runs(
                base_dirs=[base_dir], cand_dirs=[weak_dir], target=0.15, guard_slack=0.0, seed=123
            )
            self.assertFalse(res_weak["passed"])
            self.assertTrue(any("CI lower bound" in r for r in res_weak["reasons"]))

            # Fail when target exceeds reduction
            res_fail_target = bench.compare_runs(
                base_dirs=[base_dir], cand_dirs=[part_dir], target=0.80, guard_slack=0.0, seed=123
            )
            self.assertFalse(res_fail_target["passed"])
            self.assertTrue(any("target" in r for r in res_fail_target["reasons"]))

            # Pooled multi-run arithmetic
            res_pooled = bench.compare_runs(
                base_dirs=[base_dir, base_dir],
                cand_dirs=[part_dir, gold_dir],
                target=0.40,
                guard_slack=0.0,
                seed=123,
            )
            # Base total residual = 60, cand total residual = 9 + 0 = 9 -> reduction = 51/60 = 0.85
            self.assertAlmostEqual(res_pooled["reduction"], 51 / 60, places=5)
            self.assertTrue(res_pooled["passed"], res_pooled)

            # Negative target ("not worse than") skips interval rule
            res_not_worse = bench.compare_runs(
                base_dirs=[base_dir], cand_dirs=[base_dir], target=-0.05, guard_slack=0.0, seed=0
            )
            self.assertTrue(res_not_worse["passed"], res_not_worse)

            # No headroom when baseline has 0 residual
            res_no_headroom = bench.compare_runs(
                base_dirs=[gold_dir], cand_dirs=[gold_dir], target=0.40, guard_slack=0.0, seed=0
            )
            self.assertFalse(res_no_headroom["passed"])
            self.assertTrue(res_no_headroom["no_headroom"])
            self.assertTrue(any("no headroom" in r for r in res_no_headroom["reasons"]))

    def test_compare_each_guard_fails_independently_and_respects_slack(self) -> None:
        dataset = bench.load_items_dataset(EVAL_DIR / "items.json")
        dev_items = [it for it in dataset["items"] if it["split"] == "dev"]
        base_map = {it["id"]: it["input"] for it in dev_items}
        gold_map = {it["id"]: it["gold"] for it in dev_items}
        # Clean write outputs on base so write guards start at 0
        base_map["W001"] = gold_map["W001"]
        base_map["W002"] = gold_map["W002"]

        # One targeted regression per guard (+1 on candidate vs 0 on base)
        mutations: dict[str, tuple[str, str]] = {
            "unresolved": ("E001", gold_map["E001"].replace("load balancer", "ตัวกระจายโหลด")),
            "facts_missing": ("E001", gold_map["E001"].replace("42", "99")),
            "keep_missing": ("E001", gold_map["E001"].replace("เซิร์ฟเวอร์", "เครื่องแม่ข่าย")),
            "forbid_hits": ("E004", gold_map["E004"] + " maintenance"),
            "overedit": ("E005", "สาขาขอนแก่นขายดีขึ้น 12% หลังส่งฟรีครบ 500 บาทและอาจเพิ่มจุดบริการ 1 จุด"),
            "length_flags": ("E006", gold_map["E006"] + (" รายละเอียดเพิ่มเติม" * 30)),
            "write_terms_missing": ("W001", gold_map["W001"].replace("load balancer", "ตัวกระจายโหลด")),
            "write_structures": ("W001", gold_map["W001"] + " คุณสามารถตั้งค่าเพิ่มได้"),
        }

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base_dir = self._make_run(root, "base", "dev", base_map)

            for guard_name, (target_item, mutated_text) in mutations.items():
                cand_map = dict(gold_map)
                cand_map[target_item] = mutated_text
                cand_dir = self._make_run(root, f"cand_{guard_name}", "dev", cand_map)

                # Fails at slack=0.0
                res_strict = bench.compare_runs(
                    base_dirs=[base_dir],
                    cand_dirs=[cand_dir],
                    target=0.40,
                    guard_slack=0.0,
                    seed=0,
                )
                self.assertFalse(res_strict["passed"], f"Guard {guard_name} should fail at slack=0")
                self.assertFalse(res_strict["guards"][guard_name]["passed"])
                self.assertIn(target_item, res_strict["guards"][guard_name]["worse_items"])
                report_text = bench.format_compare_report(res_strict)
                self.assertIn(target_item, report_text)
                self.assertIn("GATE: FAIL", report_text)

                # Passes when slack covers the regression (delta=1.0 <= slack=1.0)
                res_slack = bench.compare_runs(
                    base_dirs=[base_dir],
                    cand_dirs=[cand_dir],
                    target=0.40,
                    guard_slack=1.0,
                    seed=0,
                )
                self.assertTrue(
                    res_slack["guards"][guard_name]["passed"],
                    f"Guard {guard_name} should pass at slack=1.0",
                )

    def test_compare_mismatched_item_sets_exits_two(self) -> None:
        dataset = bench.load_items_dataset(EVAL_DIR / "items.json")
        dev_gold = {it["id"]: it["gold"] for it in dataset["items"] if it["split"] == "dev"}
        gate_gold = {it["id"]: it["gold"] for it in dataset["items"] if it["split"] == "gate"}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dev_dir = self._make_run(root, "dev_run", "dev", dev_gold)
            gate_dir = self._make_run(root, "gate_run", "gate", gate_gold)

            err_buf = io.StringIO()
            with contextlib.redirect_stderr(err_buf):
                with self.assertRaises(SystemExit) as cm:
                    bench.main(["compare", "--base", str(dev_dir), "--cand", str(gate_dir)])
            self.assertEqual(cm.exception.code, 2)
            self.assertIn("do not cover the same item ids", err_buf.getvalue())

    def test_length_flag_against_gold_and_write_exempt(self) -> None:
        dataset = bench.load_items_dataset(EVAL_DIR / "items.json")
        by_id = {it["id"]: it for it in dataset["items"]}
        structures = dataset["structures"]

        edit_item = by_id["E001"]
        gold_text = edit_item["gold"]
        gold_len = len(gold_text.strip())

        # Output equal to gold -> ratio 1.0, no flag
        res_exact = bench.score_item(edit_item, gold_text, structures)
        self.assertAlmostEqual(res_exact["length_ratio"], 1.0, places=4)
        self.assertEqual(res_exact["length_flag"], 0)

        # Output shorter than 0.70 of gold -> flagged
        short_text = gold_text[: int(gold_len * 0.65)]
        res_short = bench.score_item(edit_item, short_text, structures)
        self.assertLess(res_short["length_ratio"], 0.70)
        self.assertEqual(res_short["length_flag"], 1)

        # Output longer than 1.40 of gold -> flagged
        long_text = gold_text + (" ขยายความเพิ่มเติม" * 20)
        res_long = bench.score_item(edit_item, long_text, structures)
        self.assertGreater(res_long["length_ratio"], 1.40)
        self.assertEqual(res_long["length_flag"], 1)

        # Write item is never flagged even when very short or very long
        write_item = by_id["W001"]
        for sample in ("สั้นมาก", write_item["gold"] * 4):
            res_w = bench.score_item(write_item, sample, structures)
            self.assertIsNone(res_w["length_ratio"])
            self.assertEqual(res_w["length_flag"], 0)

    def test_input_integrity_and_keys_changed_flag(self) -> None:
        dataset = bench.load_items_dataset(EVAL_DIR / "items.json")
        dev_gold = {it["id"]: it["gold"] for it in dataset["items"] if it["split"] == "dev"}

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run_dir = root / "run"
            bench.prepare_run(condition="bare", out_dir=run_dir, split="dev", seed=0, label="integrity")
            _write_outputs(run_dir, dev_gold)

            # Unchanged items.json -> keys_changed is False
            rep_same = bench.score_run(run_dir)
            self.assertFalse(rep_same["keys_changed"])
            self.assertEqual(rep_same["items_sha256"], rep_same["prepared_items_sha256"])
            self.assertNotIn("keys_changed=yes", bench.format_score_line(rep_same))

            # Change only a key (facts[].must) -> succeeds with keys_changed=True
            key_changed = json.loads(json.dumps(dataset))
            for it in key_changed["items"]:
                if it["id"] == "E001":
                    it["facts"][0]["must"] = "42|สี่สิบสอง"
                    break
            key_items_path = root / "items_key_changed.json"
            key_items_path.write_text(
                json.dumps(key_changed, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
            )
            rep_key = bench.score_run(run_dir, items_path=key_items_path)
            self.assertTrue(rep_key["keys_changed"])
            self.assertNotEqual(rep_key["items_sha256"], rep_key["prepared_items_sha256"])
            self.assertIn("keys_changed=yes", bench.format_score_line(rep_key))

            # Change one item's input -> exit code 2 and stderr names that item
            input_changed = json.loads(json.dumps(dataset))
            for it in input_changed["items"]:
                if it["id"] == "E003":
                    it["input"] = it["input"] + " แก้ไขต้นฉบับ"
                    break
            input_items_path = root / "items_input_changed.json"
            input_items_path.write_text(
                json.dumps(input_changed, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
            )
            err_buf = io.StringIO()
            with contextlib.redirect_stderr(err_buf):
                with self.assertRaises(SystemExit) as cm:
                    bench.score_run(run_dir, items_path=input_items_path)
            self.assertEqual(cm.exception.code, 2)
            self.assertIn("first differing item: E003", err_buf.getvalue())
            self.assertIn("inputs changed since prepare", err_buf.getvalue())

    def test_compare_always_rescores_stale_score_json(self) -> None:
        dataset = bench.load_items_dataset(EVAL_DIR / "items.json")
        dev_items = [it for it in dataset["items"] if it["split"] == "dev"]
        base_map = {it["id"]: it["input"] for it in dev_items}
        gold_map = {it["id"]: it["gold"] for it in dev_items}
        base_map["W001"] = gold_map["W001"]
        base_map["W002"] = gold_map["W002"]

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base_dir = self._make_run(root, "base", "dev", base_map)
            cand_dir = self._make_run(root, "cand", "dev", gold_map)

            # Corrupt cand/score.json with bogus high residual numbers
            stale = json.loads((cand_dir / "score.json").read_text(encoding="utf-8"))
            stale["summary"]["residual"] = 999
            stale["summary"]["facts_missing"] = 99
            for item_entry in stale["per_item"].values():
                item_entry["residual"] = 99
            (cand_dir / "score.json").write_text(
                json.dumps(stale, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
            )

            res = bench.compare_runs(
                base_dirs=[base_dir], cand_dirs=[cand_dir], target=0.40, guard_slack=0.0, seed=0
            )
            self.assertTrue(res["passed"], res)
            self.assertEqual(res["cand_residual"], 0)
            self.assertAlmostEqual(res["reduction"], 1.0)
            self.assertEqual(res["guards"]["facts_missing"]["cand_avg"], 0.0)

    def test_compare_by_category_and_by_kind_breakdowns(self) -> None:
        dataset = bench.load_items_dataset(EVAL_DIR / "items.json")
        dev_items = [it for it in dataset["items"] if it["split"] == "dev"]
        base_map = {it["id"]: it["input"] for it in dev_items}
        gold_map = {it["id"]: it["gold"] for it in dev_items}
        base_map["W001"] = gold_map["W001"]
        base_map["W002"] = gold_map["W002"]

        partial_map = dict(base_map)
        partial_map["E001"] = gold_map["E001"]
        partial_map["E002"] = gold_map["E002"]

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base_dir = self._make_run(root, "base", "dev", base_map)
            cand_dir = self._make_run(root, "cand", "dev", partial_map)

            res = bench.compare_runs(
                base_dirs=[base_dir, base_dir],
                cand_dirs=[cand_dir, cand_dir],
                target=0.40,
                guard_slack=0.0,
                seed=0,
            )
            by_cat = res["by_category"]
            by_kind = res["by_kind"]

            self.assertTrue(by_cat)
            self.assertTrue(by_kind)
            self.assertEqual(list(by_cat.keys()), sorted(by_cat.keys()))
            self.assertEqual(list(by_kind.keys()), sorted(by_kind.keys()))
            self.assertNotIn("noop", by_cat)
            self.assertNotIn("write", by_cat)

            # Pooled sums match overall totals
            self.assertEqual(sum(v["base_seeded"] for v in by_cat.values()), res["base_seeded"])
            self.assertEqual(sum(v["base_residual"] for v in by_cat.values()), res["base_residual"])
            self.assertEqual(sum(v["cand_seeded"] for v in by_cat.values()), res["cand_seeded"])
            self.assertEqual(sum(v["cand_residual"] for v in by_cat.values()), res["cand_residual"])

            self.assertEqual(sum(v["base_seeded"] for v in by_kind.values()), res["base_seeded"])
            self.assertEqual(sum(v["base_residual"] for v in by_kind.values()), res["base_residual"])
            self.assertEqual(sum(v["cand_seeded"] for v in by_kind.values()), res["cand_seeded"])
            self.assertEqual(sum(v["cand_residual"] for v in by_kind.values()), res["cand_residual"])

            report_text = bench.format_compare_report(res)
            self.assertIn("By category", report_text)
            self.assertIn("By kind", report_text)
            self.assertIn("docs_structure", report_text)
            self.assertIn("term", report_text)


if __name__ == "__main__":
    unittest.main()
