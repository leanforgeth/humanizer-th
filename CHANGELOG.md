# Changelog

## 1.0.0

รุ่นแรกของ `humanizer-th` ที่ออกแบบและวิจัยสำหรับภาษาไทยโดยเฉพาะ (ต่อยอดจาก `op7418/Humanizer-zh` รุ่น `2026-09-23` และ `blader/humanizer` v4.0.0)

- แยกสถาปัตยกรรมเป็น `skills/humanizer-th/SKILL.md` (แกนหลักกระชับแบบ progressive disclosure) + 2 ไฟล์อ้างอิง (`references/thai-patterns.md` และ `references/registers-and-voice.md`) ตามแนวทาง `docs/writing-skills.md`
- ถอดกฎเฉพาะภาษาจีนทั้งหมดและสร้างแค็ตตาล็อกภาษาไทย 24 รูปแบบใน 6 กลุ่ม (A–F) พร้อมระดับหลักฐาน (`T1 Normative/Linguistic`, `T2 Structural Calque`, `T3 Observational`) และตัวอย่าง `ก่อนแก้ / หลังแก้ / คงไว้` ที่ไม่เติมข้อเท็จจริงใหม่
- รองรับ 4 ทะเบียนภาษาไทย (บทความ/บล็อก/โซเชียล, เอกสารเทคนิคและ code-switching ไทย-อังกฤษ, รายงานธุรกิจ/วิชาการ/ข่าวรวมการคงความสุภาพแชทลูกค้า, สคริปต์พูด/พากย์รวมกฎอ่านเลข `เอ็ด`)
- เพิ่มสคริปต์ Python 3.9+ stdlib: `check_structure.py` (mask-first parser แก้บั๊ก code-fence leak ของต้นน้ำ พร้อม `--check-tokens`, `--mode prose|script` และ `--strict-lines`) และ `scan_thai_slop.py` (advisory-only exit 0 เสมอ)
- รองรับการติดตั้งผ่าน `npx` ทั้ง 2 ช่องทาง (`npx skills add leanforgeth/humanizer-th` และ `npx github:leanforgeth/humanizer-th`), Claude Code plugin, Cursor plugin, Codex `agents/openai.yaml`, และ Gemini Skills `.zip` (`scripts/export_gemini_skill.py`)
- เพิ่มชุดทดสอบ `tests/fixtures/cases.json` (22 เคสภาษาไทย), `tests/fixtures/structure.md`, `tests/test_humanizer_th.py` และ `tests/install_smoke.py`
