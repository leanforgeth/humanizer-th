#!/usr/bin/env python3
"""Compare protected Markdown parts and key tokens between source and edited files.

Read-only Python 3.9+ stdlib tool for humanizer-th.
Verifies structural and token invariants; does not prove full semantic equivalence.
"""

from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys

THAI_DIGITS = str.maketrans("๐๑๒๓๔๕๖๗๘๙", "0123456789")

THAI_UNITS = ["", "หนึ่ง", "สอง", "สาม", "สี่", "ห้า", "หก", "เจ็ด", "แปด", "เก้า"]
THAI_PLACES = ["", "สิบ", "ร้อย", "พัน", "หมื่น", "แสน"]

# High-precision spoken-script mechanical error: tens >= 20 followed by เดียว/หนึ่ง
SPOKEN_ET_ERROR_RE = re.compile(r"(?:ยี่|สาม|สี่|ห้า|หก|เจ็ด|แปด|เก้า)สิบ(?:เดียว|หนึ่ง)")

# Words that make up a Thai spoken number. Alternation is longest-first so that a
# maximal run (e.g. 'แปดสิบเอ็ด') is never split into shorter number words.
THAI_NUMBER_WORDS = (
    "ศูนย์",
    "หนึ่ง",
    "สอง",
    "สาม",
    "สี่",
    "ห้า",
    "หก",
    "เจ็ด",
    "แปด",
    "เก้า",
    "สิบ",
    "ยี่",
    "เอ็ด",
    "ร้อย",
    "พัน",
    "หมื่น",
    "แสน",
    "ล้าน",
)

THAI_DIGIT_WORDS = {
    "0": "ศูนย์",
    "1": "หนึ่ง",
    "2": "สอง",
    "3": "สาม",
    "4": "สี่",
    "5": "ห้า",
    "6": "หก",
    "7": "เจ็ด",
    "8": "แปด",
    "9": "เก้า",
}

# A standalone 'ลบ' (minus or delete verb) must not be the tail of a Thai cluster
# or leading-consonant word (หลบ, กลบ, สลบ, ตลบ, พลบ, ฉลบ), nor followed by a
# dependent vowel/tone mark that makes 'บ' the next syllable's onset (ชลบุรี, ดลบันดาล).
DELETE_VERB_RE = re.compile(r"(?<![กฉตพสห])ลบ(?![\u0E30-\u0E3A\u0E45\u0E47-\u0E4E])")

_NUMBER_WORD_ALT = "|".join(sorted(THAI_NUMBER_WORDS, key=len, reverse=True))

# A spoken reading may carry an explicit minus ('ลบห้า' for -5) and/or a decimal
# part ('หนึ่งจุดห้า' for 1.5). Only spaces and tabs may separate the sign, so 'ลบ'
# on one line never forms a number with the next line; the gap is stripped before
# the run is compared.
SPOKEN_NUMBER_RUN_RE = re.compile(
    rf"(?:(?<![กฉตพสห])ลบ[ \t]*)?(?:{_NUMBER_WORD_ALT})+(?:จุด(?:{_NUMBER_WORD_ALT})+)?"
)

# Dependent Thai marks that cannot start a new word. A number-word match directly
# followed by one is only a prefix of a longer word (สาม in สามารถ, สาม in สามี).
THAI_WORD_CONTINUATION_RE = re.compile(r"[\u0E30-\u0E3A\u0E45\u0E47-\u0E4E]")

# Ordinary Thai words that merely begin with a number word (ห้าม, เก้าอี้, พันธุ์,
# ร้อยละ). They must never satisfy a missing number.
NON_NUMBER_WORD_PREFIXES = (
    "ห้าม",
    "ห้าง",
    "สามเณร",
    "สามล้อ",
    "หกล้ม",
    "เก้าอี้",
    "พันธ",
    "พันเอก",
    "พันโท",
    "พันตรี",
    "ร้อยละ",
    "ร้อยเรียง",
    "ร้อยกรอง",
    "แสนดี",
    "แสนรู้",
    "แปดเปื้อน",
)

# Row delimiter of a Markdown pipe table, e.g. '- | -' or '| :--- | ---: |'
TABLE_DELIMITER_ROW_RE = re.compile(
    r"\A\|?[ \t]*:?-+:?[ \t]*(?:\|[ \t]*:?-+:?[ \t]*)+\|?\Z"
)

SETEXT_UNDERLINE_RE = re.compile(r"\A[ \t]{0,3}(=+|-+)[ \t]*\Z")

YAML_KEY_RE = re.compile(r"^[A-Za-z_][\w-]*:")

# Conservative Thai qualifiers: presence changes meaning, so a count drift is worth a
# human-review warning even though it never fails the check.
THAI_QUALIFIERS = (
    "ไม่",
    "ห้าม",
    "ยังไม่",
    "อาจ",
    "น่าจะ",
    "เกิน",
    "ตั้งแต่",
    "ภายใน",
    "ก่อน",
    "อย่างน้อย",
)


def int_to_thai_spoken(n: int) -> list[str]:
    """Return standard Royal Society Thai spoken word variants for 0 <= n <= 999999."""
    if n < 0 or n > 999_999:
        return []
    if n == 0:
        return ["ศูนย์"]

    def _build(num: int, omit_leading_one: bool) -> str:
        digits = [int(ch) for ch in str(num)]
        length = len(digits)
        parts: list[str] = []
        for idx, d in enumerate(digits):
            pos = length - 1 - idx
            if d == 0:
                continue
            if pos == 1:
                if d == 1:
                    parts.append("สิบ")
                elif d == 2:
                    parts.append("ยี่สิบ")
                else:
                    parts.append(THAI_UNITS[d] + "สิบ")
            elif pos == 0:
                if d == 1 and length > 1:
                    parts.append("เอ็ด")
                else:
                    parts.append(THAI_UNITS[d])
            else:
                if d == 1 and idx == 0 and omit_leading_one:
                    parts.append(THAI_PLACES[pos])
                else:
                    parts.append(THAI_UNITS[d] + THAI_PLACES[pos])
        return "".join(parts)

    variants = [_build(n, omit_leading_one=False)]
    if n >= 100 and str(n)[0] == "1":
        short = _build(n, omit_leading_one=True)
        if short not in variants:
            variants.append(short)
    return variants


def number_to_thai_spoken(token: str) -> list[str]:
    """Return standard Thai spoken word variants for an integer or decimal token.

    Integer parts use int_to_thai_spoken (0 <= n <= 999999). Decimal digits after '.'
    are read one by one after 'จุด' (e.g. 1.5 -> 'หนึ่งจุดห้า', 2.75 -> 'สองจุดเจ็ดห้า').
    """
    cleaned = token.replace(",", "")
    negative = cleaned.startswith("-")
    unsigned = cleaned[1:] if negative else cleaned

    if "." in unsigned:
        int_str, frac_str = unsigned.split(".", 1)
        if not int_str.isdigit() or not frac_str.isdigit():
            return []
        int_readings = int_to_thai_spoken(int(int_str))
        if not int_readings:
            return []
        frac_reading = "".join(THAI_DIGIT_WORDS[ch] for ch in frac_str)
        readings = [f"{reading}จุด{frac_reading}" for reading in int_readings]
    else:
        if not unsigned.isdigit():
            return []
        readings = int_to_thai_spoken(int(unsigned))

    if negative:
        return ["ลบ" + reading for reading in readings]
    return readings


def _extract_frontmatter(text: str) -> tuple[str | None, str]:
    """Return the leading YAML frontmatter block, but only when it really is YAML.

    A document may legitimately open with a '---' horizontal rule followed by prose;
    such a block is not frontmatter and must stay visible to the checks.
    """
    match = re.match(r"\A---\n(.*?\n)(?:---|\.\.\.)(?:\n|\Z)", text, re.S)
    if not match:
        return None, text
    first_line = next((line for line in match.group(1).splitlines() if line.strip()), "")
    if not YAML_KEY_RE.match(first_line):
        return None, text
    return match.group(0), text[match.end() :]


def mask_fenced_code(text: str) -> tuple[list[str], str]:
    """Mask fenced code blocks (``` or ~~~, length >= 3) with a line-by-line state machine.

    A closing fence uses the same character and is at least as long as the opening
    fence; an unclosed fence masks the rest of the file. scan_thai_slop.py reuses
    this function so both tools agree on what counts as code.
    """
    lines = text.splitlines(keepends=True)
    fenced: list[str] = []
    masked_lines: list[str] = []

    in_fence = False
    fence_char = ""
    fence_len = 0
    buf: list[str] = []

    for line in lines:
        stripped = line.lstrip(" ")
        indent = len(line) - len(stripped)
        if not in_fence:
            m = re.match(r"^(`{3,}|~{3,})([^\n]*)$", stripped.rstrip("\n"))
            if indent <= 3 and m:
                marker = m.group(1)
                info = m.group(2)
                if marker[0] == "`" and "`" in info:
                    masked_lines.append(line)
                    continue
                in_fence = True
                fence_char = marker[0]
                fence_len = len(marker)
                buf = [line]
                masked_lines.append("\n" if line.endswith("\n") else "")
                continue
            masked_lines.append(line)
        else:
            buf.append(line)
            close_re = rf"^{re.escape(fence_char)}{{{fence_len},}}[ \t]*$"
            if indent <= 3 and re.match(close_re, stripped.rstrip("\n")):
                fenced.append("".join(buf).rstrip("\n"))
                in_fence = False
                buf = []
            masked_lines.append("\n" if line.endswith("\n") else "")

    if in_fence and buf:
        fenced.append("".join(buf).rstrip("\n"))

    return fenced, "".join(masked_lines)


def _mask_html_comments(text: str) -> tuple[list[str], str]:
    comments: list[str] = []

    def _repl(match: re.Match[str]) -> str:
        comments.append(match.group(0))
        return "\n" * match.group(0).count("\n")

    masked = re.sub(r"<!--.*?-->", _repl, text, flags=re.S)
    return comments, masked


def _mask_inline_code(text: str) -> tuple[list[str], str]:
    """Extract CommonMark inline code spans (supporting multi-backtick spans)."""
    spans: list[str] = []
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        if text[i] == "`":
            j = i
            while j < n and text[j] == "`":
                j += 1
            tick_len = j - i
            close_seq = "`" * tick_len
            search_pos = j
            found = -1
            while True:
                idx = text.find(close_seq, search_pos)
                if idx == -1:
                    break
                before_ok = idx == 0 or text[idx - 1] != "`"
                after_ok = idx + tick_len == n or text[idx + tick_len] != "`"
                if before_ok and after_ok:
                    found = idx
                    break
                search_pos = idx + 1
            if found != -1 and "\n\n" not in text[j:found]:
                raw = text[j:found]
                if len(raw) >= 2 and raw[0] == " " and raw[-1] == " " and raw.strip(" "):
                    raw = raw[1:-1]
                spans.append(raw)
                out.append(" " * (found + tick_len - i))
                i = found + tick_len
                continue
            out.append(text[i:j])
            i = j
        else:
            out.append(text[i])
            i += 1
    return spans, "".join(out)


def _extract_link_targets(masked_text: str) -> list[str]:
    """Extract inline link/image targets (supporting balanced parentheses) and reference defs."""
    targets: list[str] = []
    i = 0
    n = len(masked_text)
    while i < n - 1:
        if masked_text[i] == "]" and masked_text[i + 1] == "(":
            depth = 1
            j = i + 2
            while j < n and depth > 0 and masked_text[j] != "\n":
                if masked_text[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if masked_text[j] == "(":
                    depth += 1
                elif masked_text[j] == ")":
                    depth -= 1
                j += 1
            if depth == 0:
                target = masked_text[i + 2 : j - 1].strip()
                targets.append(target)
                i = j
                continue
        i += 1

    for match in re.finditer(r"(?m)^[ \t]{0,3}\[([^\]]+)\]:[ \t]*(\S+)", masked_text):
        targets.append(f"[{match.group(1).lower()}]:{match.group(2)}")
    return targets


def _split_table_row(stripped: str) -> list[str]:
    """Split one Markdown table row (with or without outer pipes) into cells."""
    inner = stripped
    if inner.startswith("|"):
        inner = inner[1:]
    if inner.endswith("|") and not inner.endswith("\\|"):
        inner = inner[:-1]
    return re.split(r"(?<!\\)\|", inner)


def _is_pipe_bounded_row(stripped: str) -> bool:
    return stripped.startswith("|") and stripped.endswith("|") and stripped.count("|") >= 2


def _is_table_delimiter_row(stripped: str) -> bool:
    return bool(TABLE_DELIMITER_ROW_RE.match(stripped))


def _table_shape(masked_text: str) -> list[tuple[int, ...]]:
    """Group consecutive Markdown table rows and record column counts per row.

    A row counts when it is pipe-bounded (legacy form) or when it sits in a block
    anchored by a delimiter row such as '--- | ---' (tables without outer pipes).
    """
    lines = masked_text.splitlines()
    in_table = [False] * len(lines)

    for idx, line in enumerate(lines):
        if not _is_table_delimiter_row(line.strip()):
            continue
        in_table[idx] = True
        before = idx - 1
        while before >= 0 and "|" in lines[before]:
            in_table[before] = True
            before -= 1
        after = idx + 1
        while after < len(lines) and "|" in lines[after]:
            in_table[after] = True
            after += 1

    for idx, line in enumerate(lines):
        if _is_pipe_bounded_row(line.strip()):
            in_table[idx] = True

    tables: list[tuple[int, ...]] = []
    current: list[int] = []
    for idx, line in enumerate(lines):
        if in_table[idx]:
            current.append(len(_split_table_row(line.strip())))
        else:
            if current:
                tables.append(tuple(current))
                current = []
    if current:
        tables.append(tuple(current))
    return tables


def _extract_headings(masked_text: str) -> list[str]:
    """Collect ATX headings plus Setext headings (=== / --- underline).

    A '---' line directly under prose is a Setext H2; a '---' line after a blank
    line is a thematic break and is ignored. The stored Setext entry keeps both
    the heading text and its underline so a level change is still detected.
    """
    headings: list[str] = []
    lines = masked_text.splitlines()
    for idx, line in enumerate(lines):
        if re.match(r"^[ \t]{0,3}#{1,6}[ \t]+", line):
            headings.append(line)
            continue
        underline = SETEXT_UNDERLINE_RE.match(line)
        if not underline or idx == 0:
            continue
        marker = underline.group(1)
        if marker[0] == "-" and len(marker) < 2:
            continue  # a single '-' is an empty list item, not a Setext underline
        previous = lines[idx - 1]
        stripped_previous = previous.strip()
        if not stripped_previous:
            continue  # thematic break after a blank line
        if re.match(r"^(?:#{1,6}\s|>|\||```|~~~|[-*+]\s|\d+[.)]\s)", stripped_previous):
            continue  # previous line is already a block of another kind
        headings.append(previous + "\n" + line)
    return headings


def protected_parts(text: str, *, strict_lines: bool = False) -> dict[str, object]:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    frontmatter, body = _extract_frontmatter(normalized)
    fenced_code, body_no_fence = mask_fenced_code(body)
    html_comments, body_no_comments = _mask_html_comments(body_no_fence)
    inline_code, masked = _mask_inline_code(body_no_comments)

    headings = _extract_headings(masked)
    link_targets = _extract_link_targets(masked)
    # Autolinks (<https://...>, <mailto:...>) are deleted by HTML-tag stripping later,
    # so record them as link targets before they disappear.
    link_targets.extend(
        re.findall(r"<(?:[A-Za-z][A-Za-z0-9+.-]*://[^>\s]+|mailto:[^>\s]+)>", masked)
    )
    explicit_ids = sorted(
        re.findall(r"""<[^>]+\bid=(?:"[^"]+"|'[^']+')[^>]*>""", masked)
        + re.findall(r"\{#[A-Za-z0-9_.:-]+\}", masked)
    )

    if strict_lines:
        table_rows: object = re.findall(r"(?m)^[ \t]*\|.*\|[ \t]*$", masked)
        ordered_steps: object = re.findall(r"(?m)^[ \t]*\d+\.[ \t]+.+$", masked)
    else:
        table_rows = [list(shape) for shape in _table_shape(masked)]
        ordered_steps = [
            int(m.group(1))
            for m in re.finditer(r"(?m)^[ \t]*(\d+)\.[ \t]+\S", masked)
        ]

    return {
        "frontmatter": frontmatter,
        "fenced_code": fenced_code,
        "html_comments": html_comments,
        "inline_code": inline_code,
        "headings": headings,
        "link_targets": link_targets,
        "table_rows": table_rows,
        "ordered_steps": ordered_steps,
        "explicit_ids": explicit_ids,
    }


def _prose_for_tokens(text: str) -> str:
    """Return body text with frontmatter, code, comments, HTML tags, URLs in links, and blockquotes masked."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    _, body = _extract_frontmatter(normalized)
    _, body = mask_fenced_code(body)
    _, body = _mask_html_comments(body)
    _, body = _mask_inline_code(body)
    # Remove HTML tags so <a id="..."> doesn't pollute comparator counts. The tag name
    # must be followed by whitespace, '/', or '>' so autolinks (<https://...>) survive.
    body = re.sub(r"</?[A-Za-z][A-Za-z0-9-]*(?:\s[^>\n]*)?/?>", " ", body)
    # Remove line-leading Markdown blockquote markers '>'
    body = re.sub(r"(?m)^[ \t]*(?:>[ \t]?)+", "", body)
    return body


def _strip_markdown_link_targets(text: str) -> str:
    """Remove (...target...) after ']' supporting balanced parentheses."""
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        if i + 1 < n and text[i] == "]" and text[i + 1] == "(":
            depth = 1
            j = i + 2
            while j < n and depth > 0 and text[j] != "\n":
                if text[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if text[j] == "(":
                    depth += 1
                elif text[j] == ")":
                    depth -= 1
                j += 1
            if depth == 0:
                out.append("]")
                i = j
                continue
        out.append(text[i])
        i += 1
    return "".join(out)


def extract_tokens(text: str) -> dict[str, Counter[str]]:
    prose = _prose_for_tokens(text)
    # Strip Markdown inline link targets and reference definitions (already verified in link_targets)
    prose_no_links = _strip_markdown_link_targets(prose)
    prose_no_links = re.sub(r"(?m)^[ \t]{0,3}\[[^\]]+\]:[ \t]*\S+.*$", "", prose_no_links)

    urls = Counter(re.findall(r"https?://[^\s<>)\]]+", prose_no_links))
    emails = Counter(
        re.findall(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b", prose_no_links)
    )

    # Remove bare URLs before extracting comparators/numbers so URL digits don't double-count
    prose_no_urls = re.sub(r"https?://[^\s<>)\]]+", " ", prose_no_links)

    comparators = Counter(
        re.findall(
            r"(?:>=|<=|!=|==|≥|≤|(?<![A-Za-z0-9_-])[<>](?=\s*[\d๐-๙]))",
            prose_no_urls,
        )
    )
    # Normalize Thai digits to Arabic digits for multiset comparison, and fold the
    # typographic minus U+2212 into ASCII '-' so dash style alone never fails.
    digit_prose = prose_no_urls.translate(THAI_DIGITS).replace("−", "-")
    # A leading minus is part of the number only after whitespace, line start or
    # opening punctuation: '-5' is negative, '1-5' is a range and 'ข้อ-1' is 1.
    numbers = Counter(
        re.findall(r"(?:(?<![A-Za-z0-9_฀-๿-])-)?\d+(?:,\d{3})*(?:\.\d+)?%?", digit_prose)
    )
    return {
        "urls": urls,
        "emails": emails,
        "comparators": comparators,
        "numbers": numbers,
    }


def extract_qualifiers(text: str) -> Counter[str]:
    """Count conservative Thai qualifiers in prose only (protected parts excluded).

    'ไม่' excludes the 'ยังไม่' it overlaps, and 'อาจ' ignores 'อาจารย์'.
    """
    prose = _prose_for_tokens(text)
    counts: Counter[str] = Counter()
    for qualifier in THAI_QUALIFIERS:
        if qualifier == "ไม่":
            found = prose.count("ไม่") - prose.count("ยังไม่")
        elif qualifier == "อาจ":
            found = len(re.findall(r"อาจ(?!ารย์)", prose))
        else:
            found = prose.count(qualifier)
        if found > 0:
            counts[qualifier] = found
    return counts


def qualifier_warnings(source_text: str, edited_text: str) -> dict[str, dict[str, int]]:
    """Return warning-only qualifier count drifts; never affects the exit code."""
    missing = extract_qualifiers(source_text) - extract_qualifiers(edited_text)
    added = extract_qualifiers(edited_text) - extract_qualifiers(source_text)
    warnings: dict[str, dict[str, int]] = {}
    if missing:
        warnings["missing"] = dict(sorted(missing.items()))
    if added:
        warnings["added"] = dict(sorted(added.items()))
    return warnings


def _extract_spoken_number_runs(text: str) -> Counter[str]:
    """Extract maximal Thai spoken-number runs, cut short by non-number words.

    A number word that only begins an ordinary Thai word is never a number, whether
    it opens the run ('สามารถ', 'ห้าม') or sits inside it ('สิบห้าม' is 10,
    'สองพันธุ์' is 2, 'ลบห้าม' is nothing). Runs are keyed with all whitespace
    removed so 'ลบ ห้า' and 'ลบห้า' compare equal.
    """
    runs: Counter[str] = Counter()
    for match in SPOKEN_NUMBER_RUN_RE.finditer(text):
        end = match.end()
        cut = end
        for pos in range(match.start(), end):
            if text.startswith(NON_NUMBER_WORD_PREFIXES, pos):
                cut = pos
                break
        if cut == end and end < len(text) and THAI_WORD_CONTINUATION_RE.match(text, end):
            continue
        run = re.sub(r"\s+", "", match.group(0)[: cut - match.start()])
        if run.endswith("จุด"):
            run = run[:-3]
        if not run or run == "ลบ":
            continue
        runs[run] += 1
    return runs


def compare_tokens(
    source_text: str, edited_text: str, *, mode: str = "prose"
) -> tuple[dict[str, bool], dict[str, object]]:
    src = extract_tokens(source_text)
    dst = extract_tokens(edited_text)
    checks: dict[str, bool] = {}
    diffs: dict[str, object] = {}

    for key in ("urls", "emails", "comparators"):
        ok = src[key] == dst[key]
        checks[key] = ok
        if not ok:
            diffs[key] = {
                "missing": dict(src[key] - dst[key]),
                "added": dict(dst[key] - src[key]),
            }

    # Numbers comparison (with optional Thai spoken-word equivalence in --mode script)
    missing_nums = Counter(src["numbers"] - dst["numbers"])
    added_nums = Counter(dst["numbers"] - src["numbers"])
    converted_ok: list[dict[str, str]] = []

    if mode == "script" and missing_nums:
        # Match whole spoken-number runs only. Substring matching ('สิบ' inside
        # 'แปดสิบเอ็ด', 'สาม' inside 'สามารถ') must never satisfy a missing number.
        edited_prose = _prose_for_tokens(edited_text)
        runs = _extract_spoken_number_runs(edited_prose)
        # 'ลบ' is also the ordinary verb 'delete', so the source document's own use
        # of standalone 'ลบ' (excluding หลบ/กลบ/สลบ/ตลบ/พลบ/ฉลบ and syllables like ชลบุรี)
        # may let a ลบ-prefixed run stand for a positive number, once per use.
        delete_verb_budget = len(DELETE_VERB_RE.findall(_prose_for_tokens(source_text)))
        spoken_items: list[tuple[str, bool, bool, bool, list[str]]] = []
        for tok in missing_nums:
            variants = number_to_thai_spoken(tok)
            if not variants:
                continue
            cleaned = tok.replace(",", "")
            is_decimal = "." in cleaned
            is_negative = cleaned.startswith("-")
            is_positive = not is_negative and any(ch in "123456789" for ch in cleaned)
            spoken_items.append(
                (
                    tok,
                    is_decimal,
                    is_negative,
                    is_positive,
                    sorted(variants, key=len, reverse=True),
                )
            )
        spoken_items.sort(key=lambda item: (-len(item[4][0]), -len(item[0]), item[0]))

        def _match_spoken(
            items: list[tuple[str, bool, bool, bool, list[str]]],
            *,
            use_delete_budget: bool,
        ) -> None:
            nonlocal delete_verb_budget
            for token, _is_dec, _is_neg, is_positive, variants in items:
                if token not in missing_nums:
                    continue
                if use_delete_budget and not is_positive:
                    continue
                count = missing_nums[token]
                matched_count = 0
                for variant in variants:
                    key = ("ลบ" + variant) if use_delete_budget else variant
                    while count > 0 and runs.get(key, 0) > 0:
                        if use_delete_budget and delete_verb_budget <= 0:
                            break
                        runs[key] -= 1
                        if use_delete_budget:
                            delete_verb_budget -= 1
                        count -= 1
                        matched_count += 1
                        converted_ok.append({"source": token, "spoken": key})
                if matched_count:
                    missing_nums[token] -= matched_count
                    if missing_nums[token] <= 0:
                        del missing_nums[token]

        decimal_items = [item for item in spoken_items if item[1]]
        integer_items = [item for item in spoken_items if not item[1]]

        # Pass 1: match decimal tokens first so a real decimal run ('หนึ่งจุดห้า') is
        # consumed before any unconsumed 'XจุดY' run is split into two integers.
        _match_spoken(decimal_items, use_delete_budget=False)
        if delete_verb_budget > 0:
            _match_spoken(decimal_items, use_delete_budget=True)

        # Unconsumed 'XจุดY' runs may use 'จุด' as the noun "point/spot" between two
        # integers (e.g. 'มี 3 จุด 5 คน' -> 'มีสามจุดห้าคน'). Split them into X and Y
        # before matching integer tokens.
        for run_key in [k for k, cnt in runs.items() if cnt > 0 and "จุด" in k]:
            cnt = runs.pop(run_key)
            left, right = run_key.split("จุด", 1)
            if left and left != "ลบ":
                runs[left] += cnt
            if right and right != "ลบ":
                runs[right] += cnt

        # Pass 2: match integer tokens, then allow standalone source 'ลบ' verbs to
        # satisfy a 'ลบ'-prefixed positive integer ('ลบ 5 ไฟล์' -> 'ลบห้าไฟล์').
        _match_spoken(integer_items, use_delete_budget=False)
        if delete_verb_budget > 0:
            _match_spoken(integer_items, use_delete_budget=True)

    nums_ok = not missing_nums and not added_nums
    checks["numbers"] = nums_ok
    if not nums_ok:
        diffs["numbers"] = {
            "missing": dict(missing_nums),
            "added": dict(added_nums),
        }
    if converted_ok:
        diffs["script_spoken_conversions"] = converted_ok

    if mode == "script":
        edited_prose = _prose_for_tokens(edited_text)
        bad_et = SPOKEN_ET_ERROR_RE.findall(edited_prose)
        checks["spoken_et_rule"] = len(bad_et) == 0
        if bad_et:
            diffs["spoken_et_errors"] = bad_et

    return checks, diffs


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


def main(argv: list[str] | None = None) -> int:
    _configure_console()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Original source Markdown or text file")
    parser.add_argument("edited", type=Path, help="Edited copy to verify")
    parser.add_argument(
        "--strict-lines",
        action="store_true",
        help="Require exact line-for-line match for table_rows and ordered_steps",
    )
    parser.add_argument(
        "--check-tokens",
        action="store_true",
        help="Also verify preservation of comparators (>=, >), numbers, URLs, and emails",
    )
    parser.add_argument(
        "--mode",
        choices=("prose", "script"),
        default="prose",
        help="Token checking mode: prose (default) or script (allows valid Thai spoken numbers like เอ็ด)",
    )
    args = parser.parse_args(argv)

    loaded: list[str] = []
    for path in (args.source, args.edited):
        if not path.is_file():
            print(f"Error: file not found: {path}", file=sys.stderr)
            return 2
        try:
            loaded.append(path.read_text(encoding="utf-8-sig"))
        except (UnicodeDecodeError, OSError) as exc:
            print(f"Error: cannot read {path}: {_one_line(exc)}", file=sys.stderr)
            return 2
    src_text, dst_text = loaded

    before = protected_parts(src_text, strict_lines=args.strict_lines)
    after = protected_parts(dst_text, strict_lines=args.strict_lines)
    checks = {key: before[key] == after[key] for key in before}

    payload: dict[str, object] = {
        "mode": args.mode,
        "strict_lines": args.strict_lines,
        "preserved": checks,
    }
    passed = all(checks.values())

    if args.check_tokens:
        token_checks, token_diffs = compare_tokens(src_text, dst_text, mode=args.mode)
        payload["tokens_preserved"] = token_checks
        if token_diffs:
            payload["token_diffs"] = token_diffs
        passed = passed and all(token_checks.values())
        # Warning-only: qualifier drift is reported for human review, never failed.
        warnings = qualifier_warnings(src_text, dst_text)
        if warnings:
            payload["warnings"] = {"thai_qualifiers": warnings}

    payload["passed"] = passed
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
