#!/usr/bin/env python3
"""Read-only advisory scanner for Thai AI-writing and translationese cues.

Always exits 0 on a valid scan. Hits are editing clues, never proof of AI authorship
and never mandatory edits. Uses Python 3.9+ standard library only.
"""

from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys

# Shared line-by-line fenced-code masking so both bundled tools agree on what is code.
# The module sits next to this script, so no extra import path is needed. Bytecode is
# disabled first: a scripts/__pycache__ directory fails validate_package and pollutes
# installed skill directories.
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from check_structure import mask_fenced_code  # noqa: E402

YAML_KEY_RE = re.compile(r"^[A-Za-z_][\w-]*:")

# Advisory rule specification:
# (rule_id, signal_level, evidence_tier, regex, why, keep_when)
RULES: list[tuple[str, str, str, re.Pattern[str], str, str]] = [
    # --- High-signal mechanical ORST errors, spoken 'เอ็ด' bugs, chatbot residue, hollow openers ---
    (
        "ORST_DOUBLE_EXEMPLIFY_PEN_TON",
        "high_signal",
        "T1_normative",
        re.compile(r"เช่น[^\n.!?]{1,80}?เป็นต้น(?!ไป|แบบ|เหตุ|ทุน|ตอ|กำเนิด|น้ำ)"),
        "ใช้ 'เช่น ... เป็นต้น' ซ้ำซ้อนตามหลักราชบัณฑิตยสภา",
        "คงไว้เมื่ออยู่ในคำพูดอ้างอิงตรงหรือการยกตัวอย่างข้อผิดพลาดเพื่ออธิบาย",
    ),
    (
        "ORST_ATHI_CHEN",
        "high_signal",
        "T1_normative",
        re.compile(r"อาทิเช่น"),
        "ใช้ 'อาทิเช่น' ซ้ำซ้อน ควรเลือก 'อาทิ' หรือ 'เช่น' อย่างใดอย่างหนึ่ง",
        "คงไว้เฉพาะในคำพูดอ้างอิงตรง",
    ),
    (
        "ORST_PEN_TON_ETC",
        "high_signal",
        "T1_normative",
        re.compile(r"เป็นต้น\s*ฯลฯ|ฯลฯ\s*เป็นต้น"),
        "ใช้ 'เป็นต้น' ร่วมกับ 'ฯลฯ' ซ้ำซ้อนกัน",
        "คงไว้เฉพาะในคำพูดอ้างอิงตรง",
    ),
    (
        "ORST_DAI_KAE_ETC",
        "high_signal",
        "T1_normative",
        re.compile(r"ได้แก่[^\n.!?]{1,80}?(?:ฯลฯ|เป็นต้น(?!ไป|แบบ|เหตุ|ทุน|ตอ|กำเนิด|น้ำ))"),
        "ไม่ใช้ 'ฯลฯ' หรือ 'เป็นต้น' ต่อท้าย 'ได้แก่' ซึ่งใช้แจกแจงครบชุด",
        "คงไว้เฉพาะในคำพูดอ้างอิงตรง",
    ),
    (
        "ORST_MAIYAMOK_GRAMMAR",
        "high_signal",
        "T1_normative",
        re.compile(r"คน\s*ๆ\s*นี้|ผล\s*ๆ\s*ละ|นา\s*ๆ"),
        "ใช้ไม้ยมกผิดไวยากรณ์ (คนละชนิดคำหรือคำซ้ำรูปเดิม เช่น คนคนนี้, นานา)",
        "คงไว้เฉพาะในคำพูดอ้างอิงตรง",
    ),
    (
        "SPOKEN_ET_TENS_ERROR",
        "high_signal",
        "T1_normative",
        re.compile(r"(?:ยี่|สาม|สี่|ห้า|หก|เจ็ด|แปด|เก้า)สิบ(?:เดียว|หนึ่ง)"),
        "คำอ่านตัวเลขหลักหน่วย 1 หลังหลักสิบต้องใช้ 'เอ็ด' (เช่น แปดสิบเอ็ด) ไม่ใช่ เดียว/หนึ่ง",
        "คงไว้เฉพาะชื่อเฉพาะหรือรหัสสื่อสารที่จงใจเลี่ยงเสียงซ้ำ",
    ),
    (
        "CHATBOT_OPENER_FILLER",
        "high_signal",
        "T2_structural",
        re.compile(
            r"(?:แน่นอน(?:ครับ|ค่ะ)!?\s*(?:ยินดี|คำถาม|ผมยินดี|ดิฉันยินดี)|คำถามที่ยอดเยี่ยม(?:มาก)?)"
        ),
        "เศษคำทักทายหรือเยินยอแบบแชตบอตที่ไม่ใช่เนื้อหาของงาน",
        "คงไว้เมื่อเป็นบทสนทนาที่ตั้งใจให้มีตัวละครแชตบอต",
    ),
    (
        "CHATBOT_CLOSER_FILLER",
        "high_signal",
        "T2_structural",
        re.compile(
            r"หวังว่าข้อมูลนี้จะเป็นประโยชน์(?:นะครับ|นะคะ)?|หาก(?:คุณ)?มีคำถามเพิ่มเติม(?:สามารถ)?(?:แจ้ง|สอบถาม)ได้เลย"
        ),
        "ประโยคปิดท้ายสำเร็จรูปแบบแชตบอต",
        "คงไว้เมื่อตั้งใจเขียนเป็นข้อความตอบกลับบริการลูกค้าที่ผู้เขียนต้องการปิดท้ายลักษณะนี้",
    ),
    (
        "HOLLOW_ERA_OPENER",
        "high_signal",
        "T2_structural",
        re.compile(
            r"ในยุค(?:ดิจิทัล|ปัจจุบัน|สมัยใหม่|ที่เทคโนโลยี)?[^\n]{0,30}?(?:เปลี่ยนแปลง|พัฒนา)อย่างรวดเร็ว"
        ),
        "ประโยคเกริ่นนำสูตรสำเร็จที่มักไม่มีสาระอิสระ",
        "คงไว้เมื่อช่วงเวลาหรืออัตราการเปลี่ยนแปลงเป็นเหตุผลจริงของเนื้อหาถัดไป",
    ),
    # --- Context-dependent clues (require editorial judgment; never mechanical edits) ---
    (
        "FALSE_CONTRAST_FRAME",
        "context_clue",
        "T2_structural",
        re.compile(r"(?:ไม่เพียงแต่|ไม่ใช่แค่)[^\n]{1,70}?แต่(?:ยัง|คือ)"),
        "โครงสร้างเปรียบเทียบที่พบบ่อยในสำนวน AI ตรวจว่าทั้งสองฝั่งมีสาระอิสระหรือไม่",
        "คงไว้เมื่อทั้งสองฝั่งให้ข้อเท็จจริงต่างกันหรือแก้ความเข้าใจผิดจริง",
    ),
    (
        "PERIPHRASTIC_VERB_WRAPPER",
        "context_clue",
        "T1_normative",
        re.compile(r"(?<!ผู้)(?<!วัน)(?<!เวลา)(?<!ที่)ทำการ(?!บ้าน|แทน|ค้า|งาน|ตลาด|เกษตร|ประมง)|(?<!ผู้)ดำเนินการ(?=[ก-ฮ])"),
        "กริยาฟุ่มเฟือยแบบแปลทับ ('ทำการ/ดำเนินการ + กริยา') อาจใช้กริยาตรงแทนได้",
        "คงไว้ในขั้นตอนราชการ/กฎหมาย หรือเมื่อกริยาเดิมสื่อความไม่ครบ",
    ),
    (
        "NOMINALIZATION_CHAIN",
        "context_clue",
        "T1_normative",
        re.compile(r"มีความ(?:จำเป็น|ต้องการ|สามารถ|สำคัญ)(?:อย่างยิ่ง)?(?:ที่จะ|ในการ)"),
        "โครงสร้างอาการนามซ้อนยาวแบบแปลทับอังกฤษ อาจคลายเป็นกริยาตรงได้",
        "คงไว้เมื่อทะเบียนวิชาการหรือกฎหมายต้องการความห่างและความเป็นกลาง",
    ),
    (
        "SIGNIFICANCE_INFLATION_TAIL",
        "context_clue",
        "T2_structural",
        re.compile(r"(?:ซึ่ง)?สะท้อนให้เห็นถึงความมุ่งมั่น|เปิดศักราชใหม่|เปรียบเสมือนสวรรค์ของ"),
        "ถ้อยคำยกหางความสำคัญหรือโฆษณาเกินจริงโดยไม่เพิ่มข้อเท็จจริง",
        "คงไว้ในคำพูดอ้างอิงตรงหรืออุปมาที่ผู้เขียนอธิบายต่อชัดเจน",
    ),
    (
        "HOLLOW_CLOSER_CLICHE",
        "context_clue",
        "T2_structural",
        re.compile(r"ท้ายที่สุดนี้\s*อนาคตของ|มาร่วม(?:ปลดล็อก|ก้าวสู่)"),
        "ประโยคปิดท้ายแนวปลุกใจหรือคำขวัญสำเร็จรูป",
        "คงไว้เมื่อเป็นสโลแกนหรือข้อความโฆษณาที่ผู้ใช้ตั้งใจให้คงไว้",
    ),
    (
        "AI_BUZZWORD_THAI",
        "context_clue",
        "T3_observational",
        re.compile(r"ปลดล็อกศักยภาพ|ไร้รอยต่อ|พลิกโฉม|ภูมิทัศน์ของ"),
        "คำฮิตเชิงสังเกตที่พบบ่อยในข้อความ LLM ภาษาไทย (ยังไม่มีคลังวัดความถี่ทางการ)",
        "คงไว้เมื่อใช้ในความหมายตรงตัวหรือเป็นศัพท์เฉพาะของบริบทนั้น",
    ),
    (
        "EM_DASH_CHAIN",
        "context_clue",
        "T3_observational",
        re.compile(r"—[^\n]{1,80}—"),
        "การใช้ยัติภาค (—) ซ้อนในบรรทัดเดียวแบบคั่นความอังกฤษ",
        "คงไว้เมื่อเป็นช่วงตัวเลขหรือสไตล์ชัดเจนจากตัวอย่างผู้เขียน",
    ),
    (
        "TECH_TERM_CALQUE",
        "context_clue",
        "T2_structural",
        re.compile(
            r"คำขอดึง(?!ดูด|ดัน|รั้ง|ตัว)|คำขอผสาน|ความขัดแย้งในการผสาน|ส่วนต่อประสานโปรแกรมประยุกต์|"
            r"จุดปลายทาง(?:ของ)?\s*(?:API|เอพีไอ)|หน่วยความจำแคช|สภาพแวดล้อมการผลิต|"
            r"ตัวแปรสภาพแวดล้อม|การรั่วไหลของหน่วยความจำ"
        ),
        "คำแปลศัพท์เทคฝืนธรรมชาติที่ทีมพัฒนาไทยมักใช้คำอังกฤษ (เช่น PR, API, endpoint, production)",
        "คงไว้ในคำพูดอ้างอิงตรง ป้ายข้อความบนหน้าจอ UI หรือเอกสารทางการที่ต้องใช้ศัพท์บัญญัติเฉพาะ",
    ),
    (
        "TECH_RACE_CONDITION_CALQUE",
        "context_clue",
        "T2_structural",
        re.compile(
            r"(?<!ท่ามกลาง)(?<!ภายใต้)(?<!เผชิญ)(?<!รับมือ)ภาวะแข่งขัน"
            r"(?!\s*(?:ใน(?:ตลาด|ธุรกิจ|อุตสาหกรรม|เศรษฐกิจ|ภาค|ย่าน|ประเทศ)|"
            r"ของ(?:ตลาด|ธุรกิจ|ร้าน|บริษัท|องค์กร|แบรนด์|สินค้า|อุตสาหกรรม|เศรษฐกิจ|"
            r"การค้า|ค้าปลีก|ผู้ประกอบการ|ผู้ให้บริการ|ค่าย|ภาค|ธนาคาร|ประเทศ)|"
            r"ระหว่าง(?:ผู้ให้บริการ|ผู้ประกอบการ|บริษัท|ร้าน|แบรนด์|ค่าย|คู่แข่ง|ธุรกิจ|"
            r"ธนาคาร|สายการบิน|องค์กร|ประเทศ|ผู้ผลิต|ผู้ขาย)|"
            r"ทาง|ด้าน|สูง|รุนแรง|เข้มข้น|ดุเดือด|ตลาด|ธุรกิจ|การค้า|ราคา|อุตสาหกรรม|"
            r"เศรษฐกิจ|ที่(?:สูง|รุนแรง|เข้มข้น|ดุเดือด)|เพิ่ม))"
        ),
        "หากหมายถึงปัญหา concurrency ในซอฟต์แวร์ ทีมพัฒนาไทยใช้ 'race condition' แทน 'ภาวะแข่งขัน'",
        "คงไว้เมื่อหมายถึงการแข่งขันทางธุรกิจ ตลาด หรือเศรษฐกิจ",
    ),
    (
        "DOCS_ALLOWS_YOU_TO",
        "context_clue",
        "T2_structural",
        re.compile(r"อนุญาตให้คุณ"),
        "สำนวนแปลจาก 'allows you to' ในเอกสารเทค อาจแก้เป็น 'ใช้...ได้' หรือ '...ได้'",
        "คงไว้เมื่อเป็นการให้สิทธิ์หรืออนุญาตตามความหมายจริง",
    ),
    (
        "DOCS_MAKE_SURE",
        "context_clue",
        "T2_structural",
        re.compile(r"ตรวจสอบให้แน่ใจว่า"),
        "สำนวนแปลจาก 'make sure that' ในเอกสารเทค อาจปรับเป็น 'เช็กว่า' โดยคงความหมายว่าเป็นการเช็ก",
        "คงไว้ในข้อความการเงิน กฎหมาย หรือประกาศทางการที่ต้องการเน้นย้ำ",
    ),
    (
        "DOCS_ERROR_THROWN",
        "context_clue",
        "T2_structural",
        re.compile(r"(?:ข้อผิดพลาด|ข้อยกเว้น|error)\s*(?:จะ)?ถูกโยน|โยน(?:ข้อผิดพลาด|ข้อยกเว้น)"),
        "สำนวนแปลตรงจาก 'an error is thrown / throws an error' อาจแก้เป็น 'คืน error' หรือ 'throw ...'",
        "คงไว้เฉพาะในคำพูดอ้างอิงตรง",
    ),
    (
        "DOCS_TRANSLATIONESE_CLAUSE",
        "context_clue",
        "T2_structural",
        re.compile(
            r"คืนค่ากลับมาซึ่ง|ส่งคืนค่ากลับมาซึ่ง|"
            r"(?<!พื้น)(?<!สถาน)(?<!หน้า)(?<!แผน)(?<!ท้อง)(?<!ผู้)(?<!สิ่ง)(?<!กรณี)ที่ซึ่ง|"
            r"ในกรณีที่คุณต้องการ(?:ที่จะ)?|(?:ต้องการ|สามารถ)ที่จะ"
        ),
        "อนุประโยคแปลทับโครงสร้างเอกสารภาษาอังกฤษ ('returns ... which', 'where', 'in case you want to')",
        "คงไว้ในงานวรรณกรรมหรือข้อความทางการที่ผู้เขียนตั้งใจใช้จังหวะประโยคนั้น",
    ),
]


def _blank_like(match: re.Match[str]) -> str:
    return "".join("\n" if ch == "\n" else " " for ch in match.group(0))


def _frontmatter_match(text: str) -> re.Match[str] | None:
    """Return the leading frontmatter block only when it really is YAML.

    A document can open with a '---' horizontal rule; the block is frontmatter only
    when its first non-empty line looks like a YAML 'key:' line.
    """
    match = re.match(r"\A---\n(.*?\n)(?:---|\.\.\.)(?=\n|\Z)", text, re.S)
    if match is None:
        return None
    first_line = next((line for line in match.group(1).splitlines() if line.strip()), "")
    if YAML_KEY_RE.match(first_line) is None:
        return None
    return match


def _mask_protected(text: str) -> str:
    """Replace frontmatter, fenced code, inline code, URLs, and direct quotes with spaces preserving newlines."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")

    # Frontmatter (only when it is real YAML)
    frontmatter = _frontmatter_match(normalized)
    if frontmatter is not None:
        normalized = (
            normalized[: frontmatter.start()]
            + _blank_like(frontmatter)
            + normalized[frontmatter.end() :]
        )
    # Fenced code blocks (``` or ~~~), same state machine as check_structure.py
    _, normalized = mask_fenced_code(normalized)
    # HTML comments
    normalized = re.sub(r"<!--.*?-->", _blank_like, normalized, flags=re.S)
    # Inline code
    normalized = re.sub(r"`[^`\n]+`", _blank_like, normalized)
    # URLs
    normalized = re.sub(r"https?://[^\s<>)\]]+", _blank_like, normalized)
    # Direct quotations (ASCII double, curly double, curly single, CJK corner quotes)
    normalized = re.sub(
        r'"[^"\n]{2,300}"|“[^”\n]{2,300}”|‘[^’\n]{2,300}’|「[^」\n]{2,300}」',
        _blank_like,
        normalized,
    )
    # Single-quoted Thai/English direct quotes preceded by whitespace/start
    normalized = re.sub(r"(?:(?<=^)|(?<=\s))'[^'\n]{2,300}'", _blank_like, normalized)
    return normalized


def scan_text(text: str) -> dict[str, object]:
    masked = _mask_protected(text)
    lines = masked.splitlines()
    raw_lines = text.replace("\r\n", "\n").replace("\r", "\n").splitlines()
    hits: list[dict[str, object]] = []

    for lineno, line in enumerate(lines, start=1):
        for rule_id, level, tier, pattern, why, keep_when in RULES:
            for match in pattern.finditer(line):
                snippet = raw_lines[lineno - 1].strip() if lineno - 1 < len(raw_lines) else match.group(0)
                hits.append(
                    {
                        "rule_id": rule_id,
                        "signal_level": level,
                        "evidence_tier": tier,
                        "line": lineno,
                        "match": match.group(0),
                        "snippet": snippet[:140],
                        "why": why,
                        "keep_when": keep_when,
                    }
                )

    # High-signal: repeated identical parenthetical English gloss >= 2 times (e.g., (API) ... (API))
    glosses: list[tuple[str, int]] = []
    for lineno, line in enumerate(lines, start=1):
        for m in re.finditer(r"[\u0E00-\u0E7F]\s*\(([A-Za-z][A-Za-z0-9 _/-]{1,35})\)", line):
            glosses.append((m.group(1).strip().lower(), lineno))
    counts = Counter(term for term, _ in glosses)
    for term, count in sorted(counts.items()):
        if count >= 2:
            first_line = next(ln for t, ln in glosses if t == term)
            hits.append(
                {
                    "rule_id": "REPEATED_ENGLISH_GLOSS",
                    "signal_level": "high_signal",
                    "evidence_tier": "T2_structural",
                    "line": first_line,
                    "match": f"({term}) x{count}",
                    "snippet": raw_lines[first_line - 1].strip()[:140],
                    "why": "ใส่วงเล็บคำภาษาอังกฤษคำเดิมซ้ำหลายครั้งในเอกสารเดียวกัน",
                    "keep_when": "คงไว้ในครั้งแรกที่แนะนำศัพท์ใหม่สำหรับผู้อ่านทั่วไป หรือเมื่ออยู่คนละเอกสารย่อย",
                }
            )

    # Context clue: 3+ consecutive bold-label bullets
    run_start = None
    run_len = 0
    for lineno, line in enumerate(lines, start=1):
        if re.match(r"^\s*[-*]\s+\*\*[^*\n]+\*\*", line):
            if run_start is None:
                run_start = lineno
            run_len += 1
        else:
            if run_len >= 3 and run_start is not None:
                hits.append(
                    {
                        "rule_id": "BOLD_BULLET_SPAM",
                        "signal_level": "context_clue",
                        "evidence_tier": "T2_structural",
                        "line": run_start,
                        "match": f"{run_len} consecutive bold bullets",
                        "snippet": raw_lines[run_start - 1].strip()[:140],
                        "why": "รายการหัวข้อย่อยขึ้นต้นด้วยตัวหนาติดกันหลายข้อแบบโครงร่าง LLM",
                        "keep_when": "คงไว้ในคู่มือหรือตารางตัวเลือกที่ต้องกวาดสายตาเร็ว",
                    }
                )
            run_start = None
            run_len = 0
    if run_len >= 3 and run_start is not None:
        hits.append(
            {
                "rule_id": "BOLD_BULLET_SPAM",
                "signal_level": "context_clue",
                "evidence_tier": "T2_structural",
                "line": run_start,
                "match": f"{run_len} consecutive bold bullets",
                "snippet": raw_lines[run_start - 1].strip()[:140],
                "why": "รายการหัวข้อย่อยขึ้นต้นด้วยตัวหนาติดกันหลายข้อแบบโครงร่าง LLM",
                "keep_when": "คงไว้ในคู่มือหรือตารางตัวเลือกที่ต้องกวาดสายตาเร็ว",
            }
        )

    high_count = sum(1 for h in hits if h["signal_level"] == "high_signal")
    clue_count = sum(1 for h in hits if h["signal_level"] == "context_clue")
    return {
        "advisory": True,
        "is_ai_detector": False,
        "note": "Advisory editorial cues only. Hits are not mandatory edits and zero hits do not guarantee quality.",
        "summary": {
            "total": len(hits),
            "high_signal": high_count,
            "context_clue": clue_count,
        },
        "hits": hits,
    }


def _configure_console() -> None:
    """Force UTF-8 on stdout/stderr so Thai output never crashes on a legacy console."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8")
        except (ValueError, OSError):
            pass


def _one_line(exc: BaseException) -> str:
    return str(exc).replace("\n", " ").replace("\r", " ")


def _read_stdin() -> str:
    buffer = getattr(sys.stdin, "buffer", None)
    if buffer is None:
        return sys.stdin.read()
    return buffer.read().decode("utf-8-sig")


def main(argv: list[str] | None = None) -> int:
    _configure_console()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path, help="Thai text or Markdown file to scan (use '-' for stdin)")
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON output")
    args = parser.parse_args(argv)

    if str(args.path) == "-":
        try:
            text = _read_stdin()
        except (UnicodeDecodeError, OSError) as exc:
            print(f"Error: cannot read stdin as UTF-8: {_one_line(exc)}", file=sys.stderr)
            return 2
    else:
        if not args.path.is_file():
            print(f"Error: file not found: {args.path}", file=sys.stderr)
            return 2
        try:
            text = args.path.read_text(encoding="utf-8-sig")
        except (UnicodeDecodeError, OSError) as exc:
            print(f"Error: cannot read {args.path}: {_one_line(exc)}", file=sys.stderr)
            return 2

    result = scan_text(text)
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        summary = result["summary"]
        print(
            f"[Advisory only — not an AI detector] total={summary['total']} "
            f"(high_signal={summary['high_signal']}, context_clue={summary['context_clue']})"
        )
        for h in result["hits"]:
            print(
                f"  L{h['line']} [{h['signal_level']}|{h['evidence_tier']}] {h['rule_id']}: {h['match']}\n"
                f"    why: {h['why']}\n"
                f"    keep_when: {h['keep_when']}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
