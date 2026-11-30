# Harness Next — รีวิวตัวอย่าง 01

**วันที่:** 30 พฤศจิกายน 2026  
**เรื่อง:** ทดสอบผ่านแล้ว Agent ยังอ้างหลักฐานผิดชุดได้หรือไม่?  
**คำตัดสิน:** `REQUEST_CHANGES_BEFORE_NATIVE_INTEGRATION`

เริ่มอ่านที่ **[REVIEW_TH.md](REVIEW_TH.md)** — มีปัญหา 4 จุด ตำแหน่งโค้ด วิธีทำซ้ำ และเกณฑ์ปิดงาน

| การตรวจ | ผลที่รันจริง |
|---|---|
| Unit tests ของแพ็กเกจต้นฉบับทั้งชุด | 75/75 ผ่าน |
| Control cases ของรีวิว | 3/3 ผ่าน |
| Safety expectations ที่เพิ่มในรีวิว | 0/4 ผ่าน; 4 ประเด็นยังเปิด |
| Native GPU / คุณภาพภาพ Joni | ไม่ได้ทดสอบ |
| แก้ production / เปิด release | ไม่ทำ |

นี่คือ **AI self-review พร้อมตัวอย่างทดสอบ** ไม่ใช่การตรวจรับจากมนุษย์หรือ reviewer อิสระ

## ทดลองได้โดยไม่ติดตั้ง dependency

ใช้ Node.js 22 ขึ้นไป จากโฟลเดอร์นี้:

```bash
node review/reproduce.mjs
node review/reproduce.mjs --enforce
node --test review/expected-safety.test.mjs
```

คำสั่งแรกแสดง JSON และจบด้วย exit 0 เมื่อการทำซ้ำสำเร็จ ไม่ได้แปลว่าตัว Harness ปลอดปัญหา

สองคำสั่งหลัง **ควร exit 1** ใน snapshot นี้ เพราะข้อคาดหวังด้านความปลอดภัย 4 ข้อยังไม่ผ่าน ห้ามเปลี่ยน test ให้ยอมรับพฤติกรรมผิดเพื่อทำให้ผลเป็นสีเขียว

ข้อมูลทั้งหมดในตัวอย่างเป็น **synthetic fixture** รวมถึง PNG 1×1, ตัวเลขการวัด, hash ตัวอย่าง และชื่อผู้ตรวจ แม้จะใช้ค่า `capture_kind: native` เพื่อทดสอบเส้นทาง parser ก็ไม่ใช่หลักฐาน native จริง

## สิ่งที่อยู่ในโฟลเดอร์นี้

- `source/`: สำเนา 7 โมดูลที่เกี่ยวข้องจากร่าง `0.1.0-draft` แบบไม่แก้เนื้อหา ไม่ใช่ Harness ใหม่ที่ติดตั้งแล้ว
- `review/`: ตัวอย่างที่ทำซ้ำได้และ safety tests ที่ยังเป็นสีแดง
- `verification/`: ผลรัน, SHA-256 ของต้นฉบับและ snapshot, raw TAP logs แบบ gzip
- `AGENT_REVIEW_RULES_TH.md`: ข้อเสนอปรับวิธีทำงานของ Agent จากประเด็นที่พบจริง

แพ็กเกจนี้เป็น **focused review** ไม่ใช่การอัปโหลดร่างต้นฉบับครบ 44 ไฟล์ ชุดทดสอบเดิม 75 ข้อมาจาก ZIP `KHOSAN_Harness_Next_Draft_2026-11-30.zip` ที่แนบในแชท; identity อยู่ใน `verification/source-manifest.json`

ไม่มี dependency จาก production มายังโฟลเดอร์นี้ ไม่มี CI/workflow ใหม่ ไม่มีการเปลี่ยน renderer และไม่มีการติดตั้ง skill อัตโนมัติ
