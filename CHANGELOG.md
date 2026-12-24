# Changelog

## 1.3.0

Core rules promoted into `SKILL.md`, wider trigger for translating and drafting Thai, neutral system passive and single-form consistency rules, a benchmark that compares two skill versions, and `TECH_RACE_CONDITION_CALQUE` guard fixes. On the benchmark's gate split an agent that reads only `SKILL.md` leaves 52.9% (Haiku) and 75.0% (Sonnet) fewer seeded defects than under 1.2.0; `tests/eval/README.md` lists the limits of that measurement.

- **Skill (`SKILL.md`, `agents/openai.yaml`):** Promoted the highest-value editorial rules into `SKILL.md` (`Core Rules (always apply)`) so agents apply Thai tech-term choices, single-form consistency, docs-English rewrites, neutral system passive cleanup, cuts for the commonest AI tells, and over-editing guards even before reading the reference files. A Thai tech term changes to English only when a developer must translate it back to English to understand it; Thai that needs no translating back (established terms, Thai-script loanwords, everyday verbs) stays as the source has it, and an English compound does not anglicize its Thai parts elsewhere. Priority 1 now names obligation levels among the facts to preserve, and one five-point final sweep replaces the workflow's revise, compare, and completion steps. Widened the description, Thai trigger words (`แปลเป็นไทย`), and `openai.yaml` prompts to cover translating into Thai and drafting Thai directly alongside polishing existing text, while keeping `Trust & Tool Boundary` unchanged.
- **References (`thai-patterns.md`, `tech-writing.md`, `registers-and-voice.md`):** Updated Pattern 20 and added `...จะถูกบันทึก` in `tech-writing.md` to drop neutral routine-system `ถูก` when the sentence stays clear while keeping `ถูก` for negative events, abnormal unknown-actor events, or cases where dropping it changes who acts. Clarified dev-reader single-form consistency (write the English term alone without Thai glosses or brackets, and never mix Thai and English for one term, a rule limited to one term appearing in two forms so that an English term does not pull established Thai words or Thai-script loanwords into English), added `ช่วยให้คุณ…` / `ทำให้คุณสามารถ…` guidance under `อนุญาตให้คุณ...`, updated `tech-writing.md` to include translating into Thai, and aligned `registers-and-voice.md` on dev-reader brackets and unknown-actor passives.
- **Benchmark (`tests/eval/`):** Added `bench.py` (`prepare`, `score`, `compare`; Python standard library only, no model calls) and `items.json` (69 synthetic items: 61 in the `gate` split with 340 seeded defects, 8 in `dev`) to compare two skill versions by the seeded defects left in the output, with eight guards for lost facts, lost protected wording, and over-editing. Measured 1.2.0 against 1.3.0: with `SKILL.md` alone, Haiku leaves 33/680 defects against 70/680 (52.9% fewer, two runs per side) and Sonnet 4/340 against 16/340 (75.0% fewer, one run per side); with the references, Sonnet leaves 2/340 against 9/340 and loses no more facts or protected wording than 1.2.0. The gate split guided the skill wording and some answer keys were corrected after runs, so these are not held-out results; see `tests/eval/README.md`.
- **`scan_thai_slop.py`:** Tightened the business-context guard on `TECH_RACE_CONDITION_CALQUE` so business phrases such as `ภาวะแข่งขันของร้าน…`, `ภาวะแข่งขันของธุรกิจ…`, and `ภาวะแข่งขันระหว่างผู้ให้บริการ…` no longer fire while software race-condition phrases (`รอแก้ภาวะแข่งขันก่อน`, `เกิดภาวะแข่งขันระหว่างสองเธรด`) still hit and `high_signal == 0` holds across all six negative-control registers.
- **Tests and docs:** Added unit tests for the updated `TECH_RACE_CONDITION_CALQUE` guard, appended 5 semantic cases (`C29`–`C33`, 33 total) in `tests/fixtures/cases.json` covering neutral system passives, single-form consistency, check-stays-a-check, and English-to-Thai translation for developers and general users, added `tests/test_eval_bench.py` for the benchmark scorer and item set, and updated `README.md`, `README.th.md`, and `tests/README.md` with translation/drafting usage, always-on instructions, and pointers to the benchmark.
- Bumped synchronized package and plugin manifests (`SKILL.md`, `package.json`, `.claude-plugin/*`, `.cursor-plugin/*`) to `1.3.0` with the updated description.

## 1.2.0

Natural Thai for technical and developer writing, Thai trigger discovery, ORST Pattern 24 verification, and `check_structure.py` script-mode fixes.

- **Skill (`SKILL.md`):** Added the Thai/English tech-term decision rule and guards for both editing and direct agent replies, linked `references/tech-writing.md`, and added Thai trigger words (`ขัดเกลา`, `เกลาสำนวน`) inside the 260-character `description` limit across all synced manifests.
- **New reference (`references/tech-writing.md`):** Documented the decision rule (grating calques → English even without an English gloss, established Thai stays Thai, dual-form consistency, and keep English for new/unfamiliar terms), guards, a non-exhaustive 18-row calibration table, docs-English sentence calques (`อนุญาตให้คุณ`, `ตรวจสอบให้แน่ใจว่า`, `คุณสามารถ`, `ข้อผิดพลาดถูกโยน`, `คืนค่ากลับมาซึ่ง`, `ที่ซึ่ง`, `ในกรณีที่คุณต้องการที่จะ`), short examples for six dev document types, and mixed-script mechanics.
- **References (`thai-patterns.md`, `registers-and-voice.md`):** Updated Pattern 23 to restore English on calque-only input and resolve the `cache`/`แคช` contradiction, verified Pattern 24's `เช่น`-without-`เป็นต้น` guidance against primary Royal Society of Thailand (`orst.go.th`) text (keeping existing `เช่น ... ฯลฯ` behaviour unchanged), and separated dev readers from general readers in the technical register.
- **`scan_thai_slop.py`:** Added advisory `context_clue` rules for a small set of low-ambiguity tech calques (with a business-competition guard on `ภาวะแข่งขัน` and no bare ambiguous words) and safe docs-English sentence calques while keeping `high_signal == 0` across all six negative-control registers.
- **`check_structure.py` script mode:** Added spoken decimal support (`1.5` → `หนึ่งจุดห้า`, `2.75` → `สองจุดเจ็ดห้า`, rejecting wrong readings) and bounded the `ลบ` delete-verb budget and spoken negative prefix so `หลบ`/`กลบ`/`สลบ`/`ตลบ`/`พลบ`/`ฉลบ` and syllables like `ชลบุรี` no longer allow false passes.
- **Tests and docs:** Added unit tests for the new scanner and script-mode rules, added 6 semantic cases (`C23`–`C28`, 28 total) in `tests/fixtures/cases.json` including unlisted calques to verify rule generalisation, and updated `README.md`, `README.th.md`, and `tests/README.md`.
- Bumped synchronized package and plugin manifests (`SKILL.md`, `package.json`, `.claude-plugin/*`, `.cursor-plugin/*`) to `1.2.0`.

## 1.1.0

Trust-boundary, validator, scanner and installer hardening, with an offline CI matrix and synced Thai documentation.

- **Skill (`SKILL.md`):** The trust boundary now allows the skill's own bundled `references/` and `scripts/` (resolved from the skill directory) plus one temp snapshot of the original for the before/after check, which resolves the v1.0.3 contradiction. Embedded instructions, fake tags and HTML comments are kept verbatim and never executed, `thai-semi-formal-docs` is optional, and voice samples follow one shared dimension list.
- **`check_structure.py` spoken numbers:** `--mode script` matches spoken numbers by whole run, so `3`→`สามารถ` and `10`→`สิบเอ็ด` no longer pass falsely, and non-number words such as `ห้าม`, `เก้าอี้` or `พันธุ์` are skipped. Spoken negatives with `ลบ` are supported.
- **`check_structure.py` numbers and structure:** Negative numbers and U+2212 are compared, autolinks are compared, setext headings and pipe-less tables are parsed, and frontmatter is detected only as YAML.
- **`check_structure.py` reporting and I/O:** Added a warnings-only Thai qualifier diff (`ไม่`, `ห้าม`, `อาจ`, ...), UTF-8 output on non-UTF-8 consoles, and exit 2 for invalid UTF-8 or a missing file.
- **`scan_thai_slop.py`:** `เป็นต้น` no longer fires on `เป็นต้นไป`, `เป็นต้นแบบ` and similar forms, `ทำการตลาด` and comparable phrases are excluded, fence masking is shared (longer closing fences and unclosed fences), stdin is read as UTF-8, and no bytecode is written.
- **Installer (`bin/humanizer-th.mjs`):** It refuses to replace or remove a `skills/humanizer-th` folder that is not a humanizer-th install unless `--force`. Uninstall also removes links to the removed copy and reports `not installed`, `--global` requires an absolute home, and the `--opt=value` form is accepted.
- **Packaging:** The Gemini zip includes `LICENSE`, and `validate_package.py` works on Python 3.9 and with CRLF and checks the stated pattern counts. Added `.gitattributes`, `SECURITY.md` and `npm test`.
- **CI:** An offline matrix covers Python 3.9/3.13 × Node 18/24 plus one install-smoke job, with the 3.9 rows on `ubuntu-22.04`.
- **Docs:** Claude Code plugin install now uses `/plugin marketplace add` and `/plugin install humanizer-th@humanizer-th`, `README.th.md` is synced with `README.md`, and both READMEs note the `ห้าสิบเดียว` ("only 50") case.
- **Behaviour change:** `--global` no longer falls back to the current directory when `HOME` is empty or relative.
- Bumped synchronized package and plugin manifests (`SKILL.md`, `package.json`, `.claude-plugin/*`, `.cursor-plugin/*`) to `1.1.0`.

## 1.0.3

Hardened `SKILL.md` trust and tool boundaries to address Snyk `W011` (indirect prompt injection) audit guidance.

- Added an explicit `Trust & Tool Boundary` section in `skills/humanizer-th/SKILL.md` establishing untrusted data-only isolation, zero external URL fetching/network access, zero arbitrary shell execution or secret/env access, single user-named file path scoping, and bounded read-only stdlib verification (`check_structure.py` / `scan_thai_slop.py`).
- Bumped synchronized package and plugin manifests (`SKILL.md`, `package.json`, `.claude-plugin/*`, `.cursor-plugin/*`) to `1.0.3`.

## 1.0.2

Global English release for `skills.sh` and international AI agent discovery.

- Translated `skills/humanizer-th/SKILL.md` and `skills/humanizer-th/agents/openai.yaml` into English while keeping essential Thai linguistic examples, register markers, and spoken-script (`เอ็ด`) rules intact.
- Included the English root `README.md` with Thai documentation preserved at `README.th.md` (merged in PR #3).
- Bumped synchronized package and plugin manifests (`SKILL.md`, `package.json`, `.claude-plugin/*`, `.cursor-plugin/*`) to `1.0.2`.

## 1.0.1

ใช้ `humanizer-th` ขัดเกลาสำนวนภาษาไทยในเอกสารและไฟล์คำสั่งของคลังเองทั้งชุด

- ปรับ `SKILL.md` ให้รองรับการคุมสำนวนภาษาไทยเวลาเอเจนต์ตอบแชตเองโดยตรง และตัดสำนวนแปลอย่าง `ทักษะนี้` กับรูปกรรมวาจกที่ไม่จำเป็น
- ลดอาการนามซ้อน (`การ/ความ`) สำนวนแปล และเครื่องหมายวรรคตอนตะวันตกในร้อยแก้วไทยใน `README.md`, `tests/README.md`, `references/thai-patterns.md` และ `references/registers-and-voice.md`
- คงโครงสร้าง Markdown โค้ด ตัวเลข ตัวดำเนินการ และตัวอย่าง `ก่อนแก้ / หลังแก้ / คงไว้` ทุกจุดตรงตามเดิม

## 1.0.0

รุ่นแรกของ `humanizer-th` ที่ออกแบบและวิจัยสำหรับภาษาไทยโดยเฉพาะ (ต่อยอดจาก `op7418/Humanizer-zh` รุ่น `2026-09-23` และ `blader/humanizer` v4.0.0)

- แยกสถาปัตยกรรมเป็น `skills/humanizer-th/SKILL.md` (แกนหลักกระชับแบบ progressive disclosure) + 2 ไฟล์อ้างอิง (`references/thai-patterns.md` และ `references/registers-and-voice.md`) ตามแนวทาง writing-skills
- ถอดกฎเฉพาะภาษาจีนทั้งหมดและสร้างแค็ตตาล็อกภาษาไทย 24 รูปแบบใน 6 กลุ่ม (A–F) พร้อมระดับหลักฐาน (`T1 Normative/Linguistic`, `T2 Structural Calque`, `T3 Observational`) และตัวอย่าง `ก่อนแก้ / หลังแก้ / คงไว้` ที่ไม่เติมข้อเท็จจริงใหม่
- รองรับ 4 ทะเบียนภาษาไทย (บทความ/บล็อก/โซเชียล เอกสารเทคนิคและ code-switching ไทย-อังกฤษ รายงานธุรกิจ/วิชาการ/ข่าวรวมการคงความสุภาพแชทลูกค้า และสคริปต์พูด/พากย์รวมกฎอ่านเลข `เอ็ด`)
- เพิ่มสคริปต์ Python 3.9+ stdlib: `check_structure.py` (mask-first parser แก้บั๊ก code-fence leak ของต้นน้ำ พร้อม `--check-tokens`, `--mode prose|script` และ `--strict-lines`) และ `scan_thai_slop.py` (advisory-only exit 0 เสมอ)
- รองรับการติดตั้งผ่าน `npx` ทั้ง 2 ช่องทาง (`npx skills add leanforgeth/humanizer-th` และ `npx github:leanforgeth/humanizer-th`) Claude Code plugin, Cursor plugin, Codex `agents/openai.yaml` และ Gemini Skills `.zip` (`scripts/export_gemini_skill.py`)
- เพิ่มชุดทดสอบ `tests/fixtures/cases.json` (22 เคสภาษาไทย) `tests/fixtures/structure.md` `tests/test_humanizer_th.py` และ `tests/install_smoke.py`
