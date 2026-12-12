# Changelog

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

- แยกสถาปัตยกรรมเป็น `skills/humanizer-th/SKILL.md` (แกนหลักกระชับแบบ progressive disclosure) + 2 ไฟล์อ้างอิง (`references/thai-patterns.md` และ `references/registers-and-voice.md`) ตามแนวทาง `docs/writing-skills.md`
- ถอดกฎเฉพาะภาษาจีนทั้งหมดและสร้างแค็ตตาล็อกภาษาไทย 24 รูปแบบใน 6 กลุ่ม (A–F) พร้อมระดับหลักฐาน (`T1 Normative/Linguistic`, `T2 Structural Calque`, `T3 Observational`) และตัวอย่าง `ก่อนแก้ / หลังแก้ / คงไว้` ที่ไม่เติมข้อเท็จจริงใหม่
- รองรับ 4 ทะเบียนภาษาไทย (บทความ/บล็อก/โซเชียล เอกสารเทคนิคและ code-switching ไทย-อังกฤษ รายงานธุรกิจ/วิชาการ/ข่าวรวมการคงความสุภาพแชทลูกค้า และสคริปต์พูด/พากย์รวมกฎอ่านเลข `เอ็ด`)
- เพิ่มสคริปต์ Python 3.9+ stdlib: `check_structure.py` (mask-first parser แก้บั๊ก code-fence leak ของต้นน้ำ พร้อม `--check-tokens`, `--mode prose|script` และ `--strict-lines`) และ `scan_thai_slop.py` (advisory-only exit 0 เสมอ)
- รองรับการติดตั้งผ่าน `npx` ทั้ง 2 ช่องทาง (`npx skills add leanforgeth/humanizer-th` และ `npx github:leanforgeth/humanizer-th`) Claude Code plugin, Cursor plugin, Codex `agents/openai.yaml` และ Gemini Skills `.zip` (`scripts/export_gemini_skill.py`)
- เพิ่มชุดทดสอบ `tests/fixtures/cases.json` (22 เคสภาษาไทย) `tests/fixtures/structure.md` `tests/test_humanizer_th.py` และ `tests/install_smoke.py`
