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


def _extract_frontmatter(text: str) -> tuple[str | None, str]:
    match = re.match(r"\A---\n(.*?\n)(?:---|\.\.\.)(?:\n|\Z)", text, re.S)
    if not match:
        return None, text
    return match.group(0), text[match.end() :]


def _mask_fenced_code(text: str) -> tuple[list[str], str]:
    """Mask fenced code blocks (``` or ~~~, length >= 3) with line-by-line state machine."""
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


def _table_shape(masked_text: str) -> list[tuple[int, ...]]:
    """Group consecutive Markdown pipe-table rows and record column counts per row."""
    tables: list[tuple[int, ...]] = []
    current: list[int] = []
    for line in masked_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("|") and stripped.endswith("|") and stripped.count("|") >= 2:
            # Count columns ignoring escaped pipes
            cols = len(re.split(r"(?<!\\)\|", stripped[1:-1]))
            current.append(cols)
        else:
            if current:
                tables.append(tuple(current))
                current = []
    if current:
        tables.append(tuple(current))
    return tables


def protected_parts(text: str, *, strict_lines: bool = False) -> dict[str, object]:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    frontmatter, body = _extract_frontmatter(normalized)
    fenced_code, body_no_fence = _mask_fenced_code(body)
    html_comments, body_no_comments = _mask_html_comments(body_no_fence)
    inline_code, masked = _mask_inline_code(body_no_comments)

    headings = re.findall(r"(?m)^[ \t]{0,3}#{1,6}[ \t]+.+$", masked)
    link_targets = _extract_link_targets(masked)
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
    _, body = _mask_fenced_code(body)
    _, body = _mask_html_comments(body)
    _, body = _mask_inline_code(body)
    # Remove HTML tags so <a id="..."> doesn't pollute comparator counts
    body = re.sub(r"</?[A-Za-z][^>\n]*>", " ", body)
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
    # Normalize Thai digits to Arabic digits for multiset comparison
    digit_prose = prose_no_urls.translate(THAI_DIGITS)
    numbers = Counter(re.findall(r"\d+(?:,\d{3})*(?:\.\d+)?%?", digit_prose))
    return {
        "urls": urls,
        "emails": emails,
        "comparators": comparators,
        "numbers": numbers,
    }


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
        remaining_prose = _prose_for_tokens(edited_text)
        # Match larger integers / longer Thai spoken strings first and consume one occurrence at a time
        # so smaller spoken words (e.g. 'สิบ' for 10) cannot collide inside larger ones ('แปดสิบเอ็ด' for 81)
        # and repeated occurrences cannot all be satisfied by a single spoken word.
        int_items = [
            (tok, int(tok.replace(",", "")))
            for tok in missing_nums
            if tok.replace(",", "").isdigit()
        ]
        int_items.sort(key=lambda pair: (-pair[1], -len(pair[0]), pair[0]))

        for token, val in int_items:
            count = missing_nums[token]
            variants = sorted(int_to_thai_spoken(val), key=len, reverse=True)
            matched_count = 0
            for _ in range(count):
                matched = next((v for v in variants if v in remaining_prose), None)
                if not matched:
                    break
                remaining_prose = remaining_prose.replace(matched, " ", 1)
                converted_ok.append({"source": token, "spoken": matched})
                matched_count += 1
            if matched_count:
                missing_nums[token] -= matched_count
                if missing_nums[token] <= 0:
                    del missing_nums[token]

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


def main(argv: list[str] | None = None) -> int:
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

    for path in (args.source, args.edited):
        if not path.is_file():
            print(f"Error: file not found: {path}", file=sys.stderr)
            return 2

    src_text = args.source.read_text(encoding="utf-8")
    dst_text = args.edited.read_text(encoding="utf-8")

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

    payload["passed"] = passed
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
