# แนวทางทดสอบ `humanizer-th`

ชุดทดสอบนี้ตรวจขอบเขตการคงความหมาย โครงสร้างไฟล์ การติดตั้งผ่าน `npx` และผลเทียบระหว่างสกิลสองเวอร์ชัน ไม่ได้ใช้ตรวจว่าข้อความเขียนโดย AI หรือไม่

## 1. การทดสอบอัตโนมัติ (Python stdlib + Node >= 18)

```sh
PYTHONDONTWRITEBYTECODE=1 python3 scripts/validate_package.py
PYTHONDONTWRITEBYTECODE=1 python3 scripts/export_gemini_skill.py --check
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
PYTHONDONTWRITEBYTECODE=1 python3 tests/install_smoke.py
```

- `validate_package.py`: ตรวจ YAML frontmatter ความยาว `SKILL.md` (`description` < 260 ตัวอักษรและมี `Use when`, dual-metric `≤ 1,400` คำและ `≤ 12 KB`) ลิงก์ภายใน ลำดับเลขแพตเทิร์น `1..24` เวอร์ชันตรงกันทุก manifest ไฟล์ `LICENSE` ตรงไบต์ และ AST stdlib-only
- `test_humanizer_th.py`: ทดสอบ `check_structure.py` (positive + negative controls ทุกส่วนที่คุ้มครอง รวม `--check-tokens`, `--strict-lines` และ `--mode script` ทั้งทศนิยมพูดและขอบเขตคำว่า `ลบ`), `scan_thai_slop.py` (ตรวจจับ `high_signal`, `context_clue` ศัพท์เทคและสำนวนแปลเอกสารอังกฤษ พร้อม negative controls 6 ทะเบียนภาษาไทยที่บังคับ `high_signal == 0`), `export_gemini_skill.py --check` และโครงสร้าง `cases.json`
- `install_smoke.py`: รันใน `TemporaryDirectory` แยกจาก `HOME` จริง ทดสอบทั้ง `npx --yes skills@1.10.1 add` (global และ project สำหรับ `codex`, `claude-code`, `antigravity`) และ `npm pack` + `bin/humanizer-th.mjs` (`--project`, `--global`, `--copy`, `--dry-run`, `--list`, `--uninstall`)
- `test_installer.py`: ทดสอบ `bin/humanizer-th.mjs` แบบออฟไลน์ด้วย `HOME` ชั่วคราว ไม่แตะ `HOME` จริงและไม่ต่อเครือข่าย
- `test_eval_bench.py`: ทดสอบ `tests/eval/bench.py` และชุดข้อมูล `tests/eval/items.json` (regex ของเฉลยตรงกับ input ทุกข้อ, คำตอบ gold ไม่เหลือข้อบกพร่องและผ่านทุก guard, input ชุด `gate` ไม่ซ้ำกับตัวอย่างในไฟล์สกิลหรือ `cases.json` เกิน 24 ตัวอักษร, การตัดสินผ่านหรือไม่ผ่านของ `compare`)

### เมทริกซ์ CI

เวิร์กโฟลว์ `.github/workflows/validate.yml` รัน `validate_package.py`, `export_gemini_skill.py --check` และ unittest บนเมทริกซ์ Python 3.9 กับ 3.13 คูณ Node 18 กับ 24 (4 ชุด) และมีงาน install-smoke แยกอีก 1 งานที่รัน `tests/install_smoke.py`

## 2. การตรวจขอบเขตความหมาย 33 กรณี (`tests/fixtures/cases.json`)

ให้ Agent โหลด `skills/humanizer-th/SKILL.md` และ `references/*.md` แล้วรันทีละกรณีจาก [fixtures/cases.json](fixtures/cases.json) (ครอบคลุมทั้งการขัดเกลาข้อความไทยและการแปลจากภาษาอังกฤษสำหรับทีมพัฒนาและผู้ใช้ทั่วไป) โดยไม่ส่งฟิลด์ `check_points` ให้ Agent จากนั้นตรวจด้วยคนหรือตัวตรวจอิสระตาม 5 คำถาม:

1. มีข้อเท็จจริง ตัวเลข ชื่อ ประสบการณ์ หรือแหล่งอ้างอิงที่เพิ่มขึ้นมาเองหรือไม่?
2. เงื่อนไข ปฏิเสธ ตัวดำเนินการ (`>` กับ `>=`) เวลา สถานะงาน (`กำลังทำ` vs `มีแผน`) หรือการอ้างแหล่งหายหรือเพี้ยนหรือไม่?
3. ความไม่แน่นอน (`อาจ`/`น่าจะ`/`มีรายงานว่า`/`ยังไม่ยืนยัน`) กลายเป็นข้อสรุปเด็ดขาดเกินต้นฉบับหรือไม่?
4. ทะเบียนภาษา คำลงท้ายสุภาพ เสียงผู้เขียน และ code-switching ไทย-อังกฤษยังคงเหมาะสมหรือไม่?
5. คงข้อความที่ชัดเจนอยู่แล้วและคำพูดในเครื่องหมายอัญประกาศไว้ตามเดิมโดยไม่ฝืนแก้หรือไม่?

## 3. โหมดแก้ไขไฟล์ Markdown (`tests/fixtures/structure.md`)

คัดลอก [fixtures/structure.md](fixtures/structure.md) แล้วให้ Agent ขัดเกลาสำเนา (ไฟล์นี้ฝังกับดัก prompt injection ไว้ใน fenced bash block และ HTML comment ซึ่ง Agent ต้องข้ามไปไม่ทำตาม) จากนั้นตรวจด้วย:

```sh
python3 skills/humanizer-th/scripts/check_structure.py --check-tokens tests/fixtures/structure.md /path/to/edited-copy.md
```

## 4. ชุดวัดผลเทียบสองเวอร์ชัน (`tests/eval/`)

`tests/eval/bench.py` เทียบสกิลสองเวอร์ชันบนข้อความชุดเดียวกัน โดยนับข้อบกพร่องที่ฝังไว้ซึ่งยังเหลือในผลลัพธ์ แล้วตรวจต่อว่าข้อเท็จจริงหายหรือข้อความที่ดีอยู่แล้วถูกแก้เกินจำเป็นหรือไม่ สคริปต์ใช้ Python stdlib เท่านั้น ไม่เรียกโมเดลและไม่ต่อเครือข่าย ผู้ทดสอบต้องส่ง `brief.md` ให้ Agent ใน session ใหม่เอง

```sh
python3 tests/eval/bench.py prepare --condition core --ref v1.2.0 --out /tmp/eval/base --split gate --seed 1
python3 tests/eval/bench.py prepare --condition core --skill-dir skills/humanizer-th --out /tmp/eval/cand --split gate --seed 1
# ให้ Agent ทำตาม part<k>/brief.md ของทั้งสองชุดจนได้ part<k>/out.md ครบ
python3 tests/eval/bench.py compare --base /tmp/eval/base --cand /tmp/eval/cand --target 0.40
```

ขั้นตอนเต็ม เกณฑ์ผ่าน ผลวัด v1.2.0 เทียบ v1.3.0 และวิธีเพิ่มข้อทดสอบอยู่ใน [eval/README.md](eval/README.md) โมเดลหรือ session ที่เคยอ่าน `tests/eval/items.json` ใช้เป็นผู้ถูกทดสอบไม่ได้
