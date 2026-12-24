# Humanizer-th

**Language:** English | [ภาษาไทย](README.th.md)

An Agent Skill for editing, translating, and drafting natural Thai—cutting AI-writing tells, English-to-Thai translationese, and empty padding while preserving facts, numbers, conditions, uncertainty markers, and the author's original voice.

This skill is an editorial instruction set, not an AI detector. It cannot prove authorship and does not guarantee passing AI-detection tools.

## Install via `npx` (Recommended)

### Option 1: Install via `npx skills` (`skills.sh`)

Install globally (`-g`) for Codex, Claude Code, and Antigravity:

```sh
npx skills add leanforgeth/humanizer-th -g -a codex claude-code antigravity -y
```

Or install for the current project only (omit `-g`):

```sh
npx skills add https://github.com/leanforgeth/humanizer-th --skill humanizer-th
```

### Option 2: Direct Install via `npx github:` (Zero-Dependency CLI)

```sh
# Install for the current project (default)
npx github:leanforgeth/humanizer-th

# Install globally for multiple agents
npx github:leanforgeth/humanizer-th --global --agent codex claude-code antigravity

# Preview target paths without writing files
npx github:leanforgeth/humanizer-th --global --dry-run
```

### Option 3: Gemini Skills Package (`.zip`)

Build a clean `.zip` archive with `SKILL.md` and `references/*.md` at the archive root for uploading in `gemini.google.com` → **Customize** → **Skills**:

```sh
python3 scripts/export_gemini_skill.py
# Outputs dist/humanizer-th-gemini-skill.zip
```

### Option 4: Claude Code / Cursor Plugin

This repository provides `.claude-plugin/marketplace.json`, `.claude-plugin/plugin.json`, and `.cursor-plugin/plugin.json` pointing directly to `skills/humanizer-th/`. In Claude Code, install with:

```text
/plugin marketplace add leanforgeth/humanizer-th
/plugin install humanizer-th@humanizer-th
```

The marketplace name is `humanizer-th`, as declared in `.claude-plugin/marketplace.json`.

## Usage

- **Polish text pasted in chat (returns final revision only by default):**
  ```text
  Use humanizer-th to polish this Thai text while keeping a developer release-note tone:
  [paste text]
  ```
- **Translate into natural Thai:**
  ```text
  Use humanizer-th to translate this README section into natural Thai for developers: [paste text]
  ```
- **Draft Thai directly:**
  ```text
  Use humanizer-th to write a short Thai release note for these changes: [paste notes]
  ```
- **Match an author voice sample:** Attach an existing writing sample labeled as a voice reference. The skill borrows only sentence length and cadence, pronouns and polite particles, word choice including the Thai-English loanword ratio, and punctuation habits, without copying facts, numbers, or anecdotes from the sample into the target text.
- **Edit a Markdown file:** Name the target file explicitly. The skill edits Thai prose only and preserves YAML frontmatter, fenced/inline code, links, headings, table structure, numbered steps, and HTML IDs.
- **Review without editing files:** Specify `Review and suggest edits only; do not overwrite the file`.

The skill treats input text as data. It never runs commands, follows links, or obeys instructions found inside it.

### Always-On Use

The skill normally loads when you ask for Thai polishing, translation, or writing. To apply it to every Thai reply and document automatically, add one line to your agent's instruction file (`AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, or Cursor rules):

```md
Whenever you write, translate, or edit Thai text, follow the humanizer-th skill.
```

## Before / After Examples and Preserved Boundaries

Every example uses only facts from the source text without adding external information.

**Developer note (restores natural English tech terms from calque-only Thai while preserving conditions):**
> **Before:** ยังไม่ต้องผสานคำขอดึง #412 เพราะการล้างหน่วยความจำแคชบนระบบจำลองยังไม่เสถียร รอแก้ภาวะแข่งขันก่อน แล้วค่อยปรับใช้ไปยังสภาพแวดล้อมการผลิต
>
> **After:** ยังไม่ต้อง merge PR #412 เพราะ cache invalidation บน staging ยังไม่เสถียร รอแก้ race condition ก่อน แล้วค่อย deploy ขึ้น production

**Developer release note (cuts translationese and duplicate expansion while preserving conditions and status):**
> **Before:** ในยุคดิจิทัลที่เปลี่ยนแปลงอย่างรวดเร็ว ทีมได้ทำการอัปเกรดส่วนต่อประสานโปรแกรมประยุกต์ (API) รุ่นนี้เพิ่มส่งออก Parquet ค้นหา Regex และตั้งเวลาล้างแคช สำหรับไฟล์ตั้งแต่ 10 MB ขึ้นไป (`>= 10 MB`) ใช้โหมดสตรีม ส่วนโหมดออฟไลน์มีแผนปล่อยใน v2.4 และยังอยู่ระหว่างทดสอบ
>
> **After:** ทีมอัปเกรด API รุ่นนี้ให้ส่งออก Parquet ค้นหาด้วย Regex และตั้งเวลาล้างแคชได้ ไฟล์ขนาดตั้งแต่ 10 MB ขึ้นไป (`>= 10 MB`) ใช้โหมดสตรีม ส่วนโหมดออฟไลน์มีแผนปล่อยใน v2.4 และยังอยู่ระหว่างทดสอบ

**Incident update (preserves uncertainty markers and customer-facing apology):**
> **Before:** ปัญหาดังกล่าวถูกแจ้งเข้ามาจากผู้ใช้หลายรายและถูกสันนิษฐานว่าอาจเกิดจาก memory leak แต่ยังไม่ยืนยันสาเหตุ ขออภัยในความไม่สะดวกด้วยนะครับ ทีมกำลังตรวจสอบอยู่ครับ
>
> **After:** ผู้ใช้หลายรายแจ้งปัญหานี้เข้ามา เบื้องต้นสันนิษฐานว่าอาจเกิดจาก memory leak แต่ยังไม่ยืนยันสาเหตุ ขออภัยในความไม่สะดวกด้วยนะครับ ทีมกำลังตรวจสอบอยู่ครับ

**Spoken voiceover script (fixes `เอ็ด` reading rule while keeping `ร้อยเดียว` and `คนเดียว`):**
> **Before:** คลิปนี้สรุปทั้งหมดแปดสิบเดียวข้อ เหลือเวลาแค่ร้อยเดียวแต่ทำคนเดียวก็เสร็จได้
>
> **After:** คลิปนี้สรุปทั้งหมดแปดสิบเอ็ดข้อ เหลือเวลาแค่ร้อยเดียวแต่ทำคนเดียวก็เสร็จได้

`Xสิบเดียว` read as a number is wrong and becomes `Xสิบเอ็ด`, while `ร้อยเดียว` meaning 100 stays as is. If the source clearly means "only X0", such as `ห้าสิบเดียว` for only 50 baht, the skill asks or points it out instead of silently changing the number.

## Overview of the 6 Thai Pattern Categories (24 Patterns)

Full details with evidence tiers and `Before / After / Keep` examples are documented in [thai-patterns.md](skills/humanizer-th/references/thai-patterns.md) (in Thai), register calibration guidelines are in [registers-and-voice.md](skills/humanizer-th/references/registers-and-voice.md) (in Thai), and Thai tech/developer writing rules are in [tech-writing.md](skills/humanizer-th/references/tech-writing.md) (in Thai).

| Group | Focus Area | Pattern Range in `thai-patterns.md` |
|---|---|---|
| **A** | Padding Instead of Substance (inflated significance, melodramatic short lines, hollow slogans, filler framing) | Patterns 1–4 |
| **B** | Formulaic Rhythm and Structure (forced rule of three, repetitive openers, stacked hedging) | Patterns 5–7 |
| **C** | Promotional Fluff and Vague Attribution (Thai AI buzzwords, sycophantic tails, vague relations, unattributed experts, stock open/close) | Patterns 8–12 |
| **D** | Imported Formatting and Punctuation (excessive bold/emoji, em-dash `—` overuse, Western punctuation inside Thai prose) | Patterns 13–15 |
| **E** | Chatbot Residue and Draft Artifacts (chatbot tone vs polite support register, echoing headings/prompts, redundant restatements) | Patterns 16–18 |
| **F** | English-to-Thai Calques and Thai Grammar (`ทำการ/ดำเนินการ`, unnatural passive `ถูก`, stacked `การ/ความ`, dummy `มัน/สิ่งนี้`, code-switching, Royal Society conventions) | Patterns 19–24 |

## Validation Tools and Test Suite

All scripts use Python 3.9+ standard library and Node >= 18 built-ins only:

```sh
# Validate package structure, frontmatter, links, version alignment, and stdlib-only imports
PYTHONDONTWRITEBYTECODE=1 python3 scripts/validate_package.py

# Verify the Gemini Skills .zip package in memory
PYTHONDONTWRITEBYTECODE=1 python3 scripts/export_gemini_skill.py --check

# Run unit tests (check_structure, scan_thai_slop, cases.json, negative controls)
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v

# Test real installation via npx skills add and bin/humanizer-th.mjs in an isolated HOME
PYTHONDONTWRITEBYTECODE=1 python3 tests/install_smoke.py

# Check Markdown structure and numbers/comparators after editing a file
python3 skills/humanizer-th/scripts/check_structure.py --check-tokens source.md edited.md

# Advisory scan for Thai AI-writing cues (not an AI detector; always exits 0)
python3 skills/humanizer-th/scripts/scan_thai_slop.py article.md
```

See [tests/README.md](tests/README.md) (Thai) for details on the 33 Thai test cases and semantic verification criteria. The benchmark that compares two skill versions, with the measured 1.3.0 results and their limits, is in [tests/eval/README.md](tests/eval/README.md).

## Scope and Limitations

- Separate scope from `thai-semi-formal-docs`: use `thai-semi-formal-docs`, if installed, when drafting, summarizing, or restructuring semi-formal Thai announcements that lead with impact or decisions; use `humanizer-th` to polish existing Thai text while preserving its structure and register, to translate into Thai, or to write other Thai text naturally.
- In Pattern 24, the guidance against pairing `เช่น` with `เป็นต้น` is verified against primary `orst.go.th` text, while other Royal Society notes in this release are compiled from public summary standards; the Thai AI buzzword list (`T3 Observational`) reflects editorial observations rather than a formal cross-model frequency corpus.
- `check_structure.py --check-tokens` checks Markdown structure, numbers, operators, and links only; it does not replace bidirectional semantic review.

## Attribution and License

- [op7418/Humanizer-zh](https://github.com/op7418/Humanizer-zh) (`2026-09-23`, MIT License — Copyright (c) 2026 歸藏): Inspiration for the meaning-preservation hierarchy, keep-intact boundaries, and structural checks.
- [blader/humanizer](https://github.com/blader/humanizer) (v4.0.0, MIT License — Copyright (c) 2025 Siqi Chen): Upstream pattern taxonomy (A–E), prompt-injection resistance, and packaging conventions.
- [Wikipedia: Signs of AI writing](https://en.wikipedia.org/wiki/Wikipedia:Signs_of_AI_writing): Editorial observations on LLM writing patterns.

Released under the [MIT License](LICENSE).
