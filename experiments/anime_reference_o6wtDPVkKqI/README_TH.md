# ทดลองรับ YouTube reference สำหรับฉากอนิเมะ 10 วินาที

คำขอเจ้าของ: ใช้ https://youtu.be/o6wtDPVkKqI?si=48pCGoaxYb152khZ เป็น input ต่อจากการคุยเรื่องเทสต์ 10 วินาทีบน GitHub โดยไม่มีคอม

## ขอบเขตจริง

งานนี้เป็น **source intake spike** ก่อนเลือกช่วงภาพและสร้างฉาก ไม่ใช่ Anime renderer และไม่แทนคลิปที่เจ้าของเลือกด้วย Training Lodge โดยเงียบ ๆ ไม่มีการแก้ production runtime/main หรือ PR งาน texture batching

ข้อมูลค้นจากภายนอกเชื่อม video ID นี้กับ MV “The Cruel Angel's Thesis” แต่ขณะสร้าง spike ยังเปิดเฟรมจากต้นฉบับไม่ได้ จึง **ยังไม่มีข้อสรุปเกี่ยวกับช็อต สี กล้อง จังหวะตัด หรือการเคลื่อนไหวในคลิปนี้** ข้อมูลชื่อจะตรวจซ้ำผ่าน YouTube oEmbed/metadata ในรายงานจริง

## สิ่งที่ทำบน GitHub

Workflow รันบน GitHub-hosted Ubuntu, timeout 8 นาที, contents:read, ไม่ใช้ self-hosted runner/คอมเจ้าของ/บริการ GPU เสริม ใช้ yt-dlp release 2026.11.23 พร้อม SHA-256 ของ zipapp ที่ตรวจจาก GitHub release API

1. รัน offline tests ด้วยวิดีโอสังเคราะห์ที่ระบุชัดว่าไม่ใช่ต้นแบบ
2. อ่าน metadata ของ video ID เดิมเท่านั้น ไม่รับ URL อื่นและไม่ทำ playlist
3. ลองรับ video-only <=480p, จำกัดไฟล์ 60MiB และเวลา subprocess โดยไม่ใช้เพลง คุกกี้ บัญชีล็อกอิน proxy หรือวิธีข้ามข้อจำกัด
4. ถ้ารับได้ แยก JPEG 20 ภาพที่ 2 ภาพ/วินาทีจากช่วง 0–10 วินาทีแรก พร้อม hash และ nominal source timestamps
5. เก็บ report/frames เป็น Actions artifact 1 วัน ไม่ commit วิดีโอต้นฉบับหรือเพลงลง Git และลบ source temporary เมื่อจบ
6. ถ้า login/bot/region/network ปิดกั้น ให้หยุดและบันทึกเหตุผลจริง ไม่สร้างเฟรมปลอมแทน

**0–10 วินาทีเป็นช่วงตรวจรับเบื้องต้น ไม่ใช่การเลือกว่าช่วงนี้เหมาะที่สุดแล้ว** ภาพ 2fps ไม่เพียงพอสำหรับวัดทุก cut หรือ frame-accurate motion ต้องเปิดดู footage ช่วงที่เลือกและตรวจละเอียดเพิ่มเติม

## ความหมายของผล

`SOURCE_FRAMES_READY_PENDING_VISUAL_REVIEW` = decode frames ได้ แต่ยังไม่มีมนุษย์/AI เปิดดูและยังไม่สร้างฉาก

`SOURCE_ACCESS_BLOCKED`, `SOURCE_RATE_LIMITED`, `SOURCE_UNAVAILABLE`, `SOURCE_TIMEOUT`, `SOURCE_PROBE_FAILED` = รับแหล่งข้อมูลไม่สำเร็จตามเหตุผล ไม่ใช่ renderer เสียและไม่ใช่หลักฐานว่าคลิปเปิดไม่ได้บนมือถือเจ้าของ

ทุกผลคง `visual_reviewed=false`, `anime_rendered=false`, `production_ready=false` จนมีงานตรวจและ render ที่แยกหลักฐานจริง

## การใช้ต่อเมื่อมีเฟรมจริง

อ่าน AGENTS.md, docs/production/VIDEO_EVIDENCE_TH.md และ docs/production/anime/README_TH.md ก่อนถอดฉาก

- บันทึกสิ่งที่เห็นพร้อม source timestamp แยกจากสิ่งที่ออกแบบเติมในพื้นที่ถูกบัง
- ตัดสินว่าต้นแบบเป็น montage หลายสถานที่หรือมีช่วงฉากต่อเนื่อง ห้ามเอา cut คนละพื้นที่ไปรวมเป็น reconstruction เดียว
- เลือก scope 10s ที่เหมาะกับความพร้อม geometry/rig ของเรา แล้วค่อยจัด storyboard และ original asset plan
- ไม่ใช้ frame ต้นฉบับเป็น photo overlay ในโลก 3D และไม่อ้างว่าแปลงวิดีโอเป็น mesh ได้อัตโนมัติจากการมี URL
- Target ทดลองที่คุยไว้คือ 10s/24fps/240 frames/portrait preview แต่ต้องอนุมัติ framing ใหม่ ไม่ crop source แล้วเรียกว่า 3D
- Source audio ไม่ใช้ในผลงานทดลอง; สถานะสิทธิ์เป็น third-party reference ยังไม่ประกาศเป็น OWNED หรืออนุญาตเผยแพร่

## Creative fields ที่รอหลักฐาน

ชื่อภายใน: KHOSAN Anime Reference Test — o6wtDPVkKqI

ประเด็นวิเคราะห์: รอเฟรมต้นฉบับ; Hook/Headline/Caption สำหรับเผยแพร่: ยังไม่ร่างเพราะยังไม่ได้เห็นเนื้อหา; Storyboard/source range: pending; Prompt ภาพ: pending geometry/style observations; CTA สำหรับตรวจรับ: “ฉากทดลองรักษารูปทรง มุมกล้อง และความต่อเนื่องจาก reference ที่เลือกได้หรือไม่?”

ห้ามใช้ข้อความ pending เหล่านี้เป็น production input หากรับต้นฉบับไม่ได้ ต้องใช้ไฟล์/ช่วงวิดีโอที่เจ้าของส่งจากมือถือหรือแหล่งที่อ่านได้ ไม่แทนด้วยคลิปอื่นที่ชื่อเหมือนกัน

## รันทดสอบโค้ด

```bash
python -B -m unittest discover -s experiments/anime_reference_o6wtDPVkKqI -p 'test_*.py' -v
python experiments/anime_reference_o6wtDPVkKqI/probe.py --yt-dlp /path/to/verified/yt-dlp --output workspace/reference-o6wtDPVkKqI
```

CLI ปฏิเสธ output directory ที่มีอยู่เพื่อไม่ผสมหลักฐานต่างรอบ ใช้ Linux/GitHub Ubuntu; process-group timeout ไม่ได้ทดสอบบน Windows โค้ดนี้ไม่ต้องติดตั้ง dependency ลง production environment
