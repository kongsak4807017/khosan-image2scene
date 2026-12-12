# CITY10 — Live Preview เท่านั้น

เจ้าของปรับคำขอเป็นหน้า Preview 10 วินาทีและลิงก์บน GitHub ไม่ส่งออกวิดีโอ/GIF รอบนี้จึงหยุดเส้นทาง capture 240 frames/FFmpeg ใน workflow และแทนด้วย build HTML + browser smoke check

## ใช้โค้ด Image2Scene จริงตรงไหน

`build_preview.py` → `build.py` → `pipeline.map_scene_builder.emit_standalone_webgl2_html` → `_map_scene_webgl2_template.html` → `ProcMeshBuilder`/`uploadSolidGeometry`/`renderFrame`.

หน้า `preview/index.html` ควบคุม `window.KHOSAN_CITY10.seekFrame(n)` ใน iframe ที่โหลด HTML ซึ่ง emitter สร้างจริง ไม่ใช้ GIF, source video, sprite sheet, Three.js renderer ใหม่ หรือรูปอ้างอิงเป็นผิวฉาก

## การใช้

กดเล่น/หยุด เริ่มใหม่ เลื่อน timeline หรือเลือกสามช็อตได้ เลือก Cel ทดลองหรือ PBR เดิมด้วย geometry เดียวกัน Default 360×640 สำหรับมือถือ เลือก 540×960 / 720×1280 ได้ เครื่องของผู้ชมเป็นผู้วาด WebGL2 แบบ live ความลื่นขึ้นกับเครื่อง ไม่ใช่วิดีโอที่ pre-render ไว้

```bash
python experiments/anime_city10/build_preview.py --output workspace/city10-preview
python -m http.server 8765 --directory workspace/city10-preview
```

## Scope และข้อจำกัด

- `cel_only_v0`: ยังไม่มี full Anime Profile V1 MRT/style-mask/paint/ink
- เป็นจักรกลคงท่า กล้องเคลื่อนสามช็อต ไม่ใช่ combat/rig validation
- ไม่ได้รับรอง native Oriverse หรือ hardware GPU performance
- `preview_smoke.py` ตรวจ play/pause/seek/repeated frame/PBR-Cel A/B และภาพตัวอย่างเพียงสามภาพ ไม่มี video export หรือ frame sequence ครบเรื่อง
- ผล CPU test ไม่ใช้แทน visual approval

## การโฮสต์

Repository ยังคง private และไม่ได้เปิด GitHub Pages เปลี่ยนสิทธิ์ หรือเผยแพร่ source footage หน้า preview แยกโฮสต์บนบัญชี Vercel ของเจ้าของโดยใช้ commit ที่ระบุ และนำลิงก์ที่ได้รับจาก deployment จริงกลับมาใส่ใน PR #3 ไม่เดา URL ก่อน deploy สำเร็จ

ใช้เฉพาะ static build output ที่มี HTML/CSS/JS/receipt ไม่มี reference movie และไม่มี credentials เปลี่ยน output แล้วต้อง deploy และตรวจ readback ใหม่

## ตรวจในรอบพัฒนา

TDD RED: preview clock ยังไม่มี → ล้มเหลวตามคาด; GREEN: CPU clock tests 5/5 ผ่านใน Linux sandbox. JavaScript syntax และ Python syntax ผ่าน. ผล integrated browser/deployment ให้ดู CI และ comment ล่าสุดใน PR #3 ไม่อนุมานว่าผ่านจากเอกสารนี้
