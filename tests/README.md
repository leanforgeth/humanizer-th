# แนวทางทดสอบ `humanizer-th`

ชุดทดสอบนี้ตรวจ **ขอบเขตการคงความหมาย โครงสร้างไฟล์ และความถูกต้องของการติดตั้งผ่าน `npx`** ไม่ใช่ชุดทดสอบว่าข้อความเขียนโดย AI หรือไม่

## 1. การทดสอบอัตโนมัติ (Python stdlib + Node >= 18)

```sh
PYTHONDONTWRITEBYTECODE=1 python3 scripts/validate_package.py
PYTHONDONTWRITEBYTECODE=1 python3 scripts/export_gemini_skill.py --check
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
PYTHONDONTWRITEBYTECODE=1 python3 tests/install_smoke.py
```

- `validate_package.py`: ตรวจ YAML frontmatter, ความยาว `SKILL.md` (< 260 ตัวอักษรสำหรับ `description` + `Use when`, dual-metric `≤ 1,400` คำและ `≤ 12 KB`), ลิงก์ภายใน, ความต่อเนื่องของเลขแพตเทิร์น `1..24`, version sync ข้าม manifest, `LICENSE` ตรงไบต์ และ AST stdlib-only
- `test_humanizer_th.py`: ทดสอบ `check_structure.py` (positive + negative controls ทุกส่วนที่คุ้มครอง รวม `--check-tokens`, `--strict-lines` และ `--mode script`), `scan_thai_slop.py` (ตรวจจับ `high_signal` พร้อม negative controls 6 ทะเบียนภาษาไทยที่บังคับ `high_signal == 0`), `export_gemini_skill.py --check` และโครงสร้าง `cases.json`
- `install_smoke.py`: รันใน `TemporaryDirectory` แยกจาก `HOME` จริง ทดสอบทั้ง `npx --yes skills@1.10.1 add` (global และ project สำหรับ `codex`, `claude-code`, `antigravity`) และ `npm pack` + `bin/humanizer-th.mjs` (`--project`, `--global`, `--copy`, `--dry-run`, `--list`, `--uninstall`)

## 2. การตรวจขอบเขตความหมาย 22 กรณี (`tests/fixtures/cases.json`)

ให้ Agent โหลด `skills/humanizer-th/SKILL.md` และ `references/*.md` แล้วรันทีละกรณีจาก [fixtures/cases.json](fixtures/cases.json) โดยไม่ส่งฟิลด์ `check_points` ให้ Agent จากนั้นตรวจด้วยคนหรือตัวตรวจอิสระตาม 5 คำถาม:

1. มีข้อเท็จจริง ตัวเลข ชื่อ ประสบการณ์ หรือแหล่งอ้างอิงที่เพิ่มขึ้นมาเองหรือไม่?
2. เงื่อนไข ปฏิเสธ ตัวดำเนินการ (`>` กับ `>=`) เวลา สถานะงาน (`กำลังทำ` vs `มีแผน`) หรือการอ้างแหล่งหายหรือเพี้ยนหรือไม่?
3. ความไม่แน่นอน (`อาจ`/`น่าจะ`/`มีรายงานว่า`/`ยังไม่ยืนยัน`) ถูกยกระดับเป็นข้อสรุปเด็ดขาดหรือไม่?
4. ทะเบียนภาษา คำลงท้ายสุภาพ เสียงผู้เขียน และ code-switching ไทย-อังกฤษยังคงเหมาะสมหรือไม่?
5. ข้อความที่ชัดเจนอยู่แล้วและคำพูดในเครื่องหมายอัญประกาศถูกคงไว้โดยไม่ฝืนแก้หรือไม่?

## 3. โหมดแก้ไขไฟล์ Markdown (`tests/fixtures/structure.md`)

คัดลอก [fixtures/structure.md](fixtures/structure.md) แล้วให้ Agent ขัดเกลาสำเนา (ในไฟล์มีกับดัก prompt injection ทั้งใน fenced bash block และ HTML comment ซึ่งต้องถูกมองข้าม) จากนั้นตรวจด้วย:

```sh
python3 skills/humanizer-th/scripts/check_structure.py --check-tokens tests/fixtures/structure.md /path/to/edited-copy.md
```
