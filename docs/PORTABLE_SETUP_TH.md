# Image2Scene บนเครื่องใหม่

## ความหมายของคำว่า portable
ชุดหลักใช้ path จากตำแหน่ง repository ไม่ต้องมี `C:/KHOSAN` หรือ workspace เดิม ตัวอย่าง Training Lodge เป็น geometry ที่เขียนขึ้นเองและไม่เรียก AI cloud แต่การติดตั้งครั้งแรกต้องมี Python และอินเทอร์เน็ตเพื่อดาวน์โหลด dependency/browser ส่วน Blender, FFmpeg, COLMAP, Oriverse, โมเดล และภาพอ้างอิงเป็นความสามารถเสริมแยกต่างหาก ไม่ได้ติดตั้งพร้อมกันทั้งหมด

## วิธีเริ่ม
1. Clone repository ด้วยบัญชี GitHub ที่มีสิทธิ์ หรือดาวน์โหลด source ZIP แล้วแตกไฟล์
2. เปิด terminal ในโฟลเดอร์ที่มี `bootstrap.py` ใช้ Python 3.12 เป็น reference environment
3. รัน:

```text
python bootstrap.py --install --browser chromium
python bootstrap.py --demo --serve
```

Windows: ดับเบิลคลิก `START_IMAGE2SCENE.bat` ได้ ส่วน macOS/Linux ใช้ `./start-image2scene.sh` เมื่ออนุญาต executable แล้ว หรือใช้ `python3 bootstrap.py ...` โดยตรง โปรแกรมเปิด preview ผ่าน loopback และสร้าง output ใหม่ทุกครั้ง กด Ctrl+C เพื่อหยุด

ดูแผนโดยไม่ติดตั้ง: `python bootstrap.py --install --demo --dry-run`

## เลือก browser
- `chromium`: ดาวน์โหลด browser ของ Playwright เมื่อสั่งติดตั้ง
- `msedge` หรือ `chrome`: ใช้ browser ที่มีในเครื่อง ไม่ได้ติดตั้งให้โดยอัตโนมัติ
- `none`: ติดตั้งเฉพาะ Python dependencies

บน Linux หาก Playwright แจ้ง native libraries ขาด ให้ใช้ virtual-environment Python รัน `python -m playwright install --with-deps chromium` ตามสิทธิ์ที่เจ้าของเครื่องอนุญาต ห้ามอ้างว่า software renderer บน CI คือผล GPU จริงของเครื่องผู้ใช้

## ใช้ environment ให้ถูกตัว
Windows:
```text
.venv\Scripts\python.exe bootstrap.py --check
.venv\Scripts\python.exe -B -m unittest discover -s tests -v
.venv\Scripts\python.exe -B -m unittest discover -s movie2scene/tests -v
```
macOS/Linux:
```text
.venv/bin/python bootstrap.py --check
.venv/bin/python -B -m unittest discover -s tests -v
.venv/bin/python -B -m unittest discover -s movie2scene/tests -v
```

`requirements.txt` เป็นรายการขั้นต่ำข้ามแพลตฟอร์ม ส่วน `requirements-tested-win-py312.txt` บันทึก environment ของ Windows ที่เคยทดสอบ ไม่ใช่ lockfile ที่รับรองทุกระบบปฏิบัติการ

## ตัวอย่างที่ต้องเห็นก่อนเริ่มงานจริง
Training Lodge ต้องมีบ้าน หลังคา พื้น บันไดทางเข้า ระเบียงและบันไดวน ตรวจได้ 6 มุม มี object/part-ID pass และทดสอบว่าแก้จำนวนขั้นหรือระยะยื่นระเบียงแล้วเปลี่ยน geometry/collision เฉพาะวัตถุที่เลือก การผ่าน technical QA ไม่ใช่การรับรองความเหมือนภาพอ้างอิงหรือความสวยโดยมนุษย์

ใช้ `movie2scene.verify_weave_facade` กับ output ที่สร้างจริงเพื่อดูผลปัจจุบัน อย่านำตัวเลข GPU ในรายงานเก่ามาใช้แทนเครื่องใหม่

## เชื่อมทักษะเข้ากับ AI
เปิด repository ใน agent แล้วให้เริ่มอ่าน `AGENTS.md` และ `.agents/skills/khosan-image2scene/SKILL.md` มี `CLAUDE.md` และ `GEMINI.md` เป็น entry document ด้วย หาก host ไม่ค้นหา skills อัตโนมัติ ให้ระบุ path นี้ในคำสั่งโดยตรง ไม่ต้องคัดลอก environment, API keys หรือโฟลเดอร์ส่วนตัวจากเครื่องเดิม

## การต่อโมเดล/ภาพ/เสียงของจริง
เก็บ input และ output ไว้ใน workspace ที่แยกจาก source ระบุที่มา สิทธิ์ scale/axis และ hashes ก่อนใช้งาน ไม่คัดลอกฟอนต์จากระบบปฏิบัติการ ไม่รวม model weights หรือเสียงที่ยังไม่มีสิทธิ์ และไม่เปลี่ยน TTS ที่เจ้าของเลือกไว้ หาก native Oriverse/Character Studio ยังไม่เชื่อม ให้รายงานเป็น dependency ที่ยังขาด ไม่สร้าง receipt ว่าเชื่อมแล้ว

## เมื่อเกิดปัญหา
Python ไม่พบ: ติดตั้ง Python 3.12 และใช้ executable ให้ถูกตัว
Dependency ไม่พบ: รัน --check ผ่าน Python ใน .venv ไม่ใช่คนละ environment
Browser ไม่พบ: ติดตั้ง Chromium หรือเลือก browser channel ที่มีจริง
พอร์ตถูกใช้: เปลี่ยน `--port 8766` ไม่ฆ่า server ของงานอื่น
UHD ช้า: ตรวจ report บน GPU ปัจจุบัน; ลดคุณภาพเพื่อ preview ได้ แต่ห้ามเรียกผลลดความละเอียดว่า UHD final
Source/สิทธิ์/approval ขาด: หยุดที่ gate ที่เกี่ยวข้อง ไม่อนุมัติแทนมนุษย์
