# RF-01 — Reference-first industrial corridor blockout

## สถานะและต้นแบบ

งานวันที่ 28 พฤศจิกายน 2026 เริ่มจากวิดีโอของเจ้าของโดยตรง ไม่ใช่ Training Lodge:

- Drive file ID: `1LNxNalcsMtiOS7G_1ZYR9y5LOPXOXqrQ`
- Source SHA-256: `1540ee85c2fc03b0757ede6286b4bc50bd0e4d2331907930eb54ed724c52d073`
- เฟรมหลัก: ขอภาพที่ 120.00 วินาที; OpenCV คืน decoded index 3596 ประมาณ PTS 119.986533 วินาที ที่ FPS 30000/1001
- PNG ของเฟรมที่เปิดตรวจ: SHA-256 `ac46cb8e1033fc9cca1e1ad8d8fe4cf43128a4e397b1a6fc3abc9713c405dac1`
- ภาพ 1280×720 / 16:9 คงตามต้นแบบเพื่อเทียบองค์ประกอบก่อน ยังไม่ crop เป็นแนวตั้ง

**GEOMETRY_CAMERA_BLOCKOUT — ยังไม่ใช่งานอนิเมะสำเร็จ ไม่เพิ่ม anime shader และยังไม่ผ่านเจ้าของตรวจรับด้านรูปทรง**

## สิ่งที่อยู่ในฉาก

สร้างชุดกระบอกทรงกลมสูงทางซ้าย กล่องอุปกรณ์แขวนเหนือช่องเปิด รถบรรทุกและผ้าคลุมทางขวา รถที่ถูกครอปมุมล่างซ้าย คนขนาดเล็กกลางภาพ และชั้นต้นไม้/อาคารระยะไกล จากสิ่งที่สังเกตได้ในเฟรมจริง

คนเป็น anonymous scale/pose mannequin เท่านั้น ไม่ใช่การสร้างตัวละครทดแทนสำหรับ Character Studio ไม่ยืนยัน anatomy, rig, facial identity หรือปฏิสัมพันธ์

เลือกฉากถนนนี้เพียงฉากเดียว ไม่เอาภาพหุ่นรบหรืออาวุธที่ตัดเข้ามาหลังประมาณ 120 วินาทีมาประกอบเป็นสถานที่เดียวกัน

## หลักวิธีและข้อจำกัด

`geometry_runtime.js` ใช้ ProcMeshBuilder/SurfaceNets/tube ของ repository เดิม การกำหนดกล้องและปริมาตรเป็น manual screen-space calibration ใช้รูปทรง extrusion มีด้านข้าง/ด้านหลังจริง ไม่มีภาพอ้างอิงหรือ video texture เข้า renderer

พิกัดภาพที่ author ไว้กลายเป็น vertex คงที่ในโลก 3D หลัง build ไม่หมุนรับกล้องเหมือน billboard แต่สเกลเมตร ความลึก และด้านที่ต้นแบบบังอยู่ยังเป็นการอนุมาน ไม่ใช่ผล photogrammetry หรือการกู้กล้องต้นฉบับที่พิสูจน์แล้ว

เลือกภาพเทาแบบ clay เพื่อตรวจ silhouette, มวลฉาก, ช่องว่าง และสเกลก่อน ไม่ใช้สี/แสงเรือง/เส้นหมึกปิดบัง geometry ที่ผิด Template GLSL 18 blocks ไม่ถูกเปลี่ยน แต่ native WebGL runtime ของผล build ยังไม่ได้ตรวจผ่านใน environment นี้

## คลิป 10 วินาทีหมายถึงอะไร

240 เฟรมที่ 24 fps: 0–2 วินาทีล็อกมุมที่จับคู่กับเฟรมต้นแบบ, 2–8.5 วินาทีเคลื่อนกล้องด้านข้างเล็กน้อยเพื่อพิสูจน์ parallax, 8.5–10 วินาทีพักภาพ

**เป็น authored camera test ไม่ใช่การยืด source shot แล้วอ้างว่ากู้ motion ได้ตรง 10 วินาที** ไม่มีเสียงและไม่มี character animation

คลิปที่ส่งในแชตเรนเดอร์ด้วย `CPU_NUMBA_ZBUFFER_CLAY` จาก buffer geometry เดียวกัน ไม่ใช่ native WebGL/Oriverse หรือผล GPU benchmark สภาพแวดล้อม Chromium คืน WebGL2 context เป็น null และปิดกั้น loopback navigation จึงไม่มีการปลด browser policy; ใช้ offline CPU rendering ที่ไม่ขอ URL แทน

## รันซ้ำ

จาก repository root ใช้ Python พร้อม numpy/scipy/OpenCV/Pillow/numba, Node.js และ FFmpeg:

```bash
python -m unittest discover -s experiments/reference_first -p 'test_*.py' -v
python experiments/reference_first/build_reference_first.py
python experiments/reference_first/export_geometry.py
python experiments/reference_first/render_cpu.py --movie
```

ผลอยู่ใน `experiments/reference_first/output/` และ `qa/` การ build ไม่ต้องดึง video เพราะรูปทรง/landmarks ถูกบันทึกเป็นข้อมูลแล้ว หากต้องตรวจ raw source bytes เพิ่ม:

```bash
python experiments/reference_first/build_reference_first.py --source /path/to/videoplayback.mp4
```

ไม่มีวิดีโอต้นฉบับหรือเฟรมต้นฉบับถูกฝังใน HTML/commit; แหล่งหลักยังเป็น Drive ของเจ้าของ `--source` ตรวจ hash ของไฟล์ที่มีสิทธิ์เข้าถึงจริง ถ้าไม่ส่งให้ลง source_validated=false ไม่เดาว่า file ถูกตรวจซ้ำแล้ว

`reference_first.html` เป็น browser prototype ใช้ engine เดิม แต่ native execution ยัง PENDING_EVIDENCE การตรวจ syntax ผ่านไม่ใช่หลักฐาน GPU ผ่าน

## ผลตรวจในรอบนี้

- ใหม่ 8 tests ผ่าน; root tests 10 ผ่าน
- movie2scene discover 29 tests มี 1 import error: `test_gaussian_bridge_r1b`, ขาด package `av` จึงไม่อ้างว่า regression ทั้งโครงการผ่าน
- Geometry: 26,694 vertices / 48,792 triangles / 10 groups
- CPU render: 1280×720, 240 frames, 10.000 วินาที, H.264, ไม่มีเสียง
- Seek กลับเฟรมแรกได้ pixel bytes เดิม และ geometry vertex/index SHA-256 คงเดิม
- เปิดตรวจต้น/กลาง/ท้าย และมุมเยื้องซ้าย/ขวาแล้ว
- พบและแก้รถมุมซ้ายถูกบังผิด depth; ส่วนต้นไม้/รถ/คนยังเป็น blockout ต้อง refine silhouette และสัดส่วนก่อน material approval

อ่าน `qa/delivery.json` สำหรับ hashes, environment, limitations และ actual test results ตัวเลขจุด anchor ที่ fit เองไม่ใช่คะแนนความเหมือนอิสระ ไม่ให้คะแนน 95–98% โดยไม่มีการเทียบที่เหมาะสม

ฐาน source ที่ใช้มาจาก source artifact ของ commit 66f4bf4 แต่ตรวจ Git blob ของ template, map_scene_builder และ façade runtime ว่าตรงกับ main 2405676 ก่อน publish ส่วนงานใน PR TB ไม่ถูก merge หรือเปลี่ยนจากการเพิ่ม experiment นี้

## Stop gate และงานถัดไป

1. ตรวจซ้าย–กลาง–ขวา ความสูงกระบอก ลักษณะรถ ช่องว่างเหนือคน และต้นไม้จาก source-vs-blockout ก่อน
2. ปรับ geometry/silhouette และลงมุมกล้องจนผ่าน โดยเก็บภาพเทียบจาก frame 3596
3. ตรวจ native renderer/GPU และ contact/occlusion ตาม scope จริง
4. จึงเริ่ม color script, ink, painted materials, light rigs และ temporal stability — ห้ามข้ามไปปรับสีบ้านตัวอย่างอีก

## บรีฟคอนเทนต์สำหรับช็อตนี้

ประเด็น: คนตัวเล็กถูกล้อมด้วยมวลเครื่องจักรขนาดใหญ่ ความกดดันเกิดจากสเกลและช่องว่าง ไม่ใช่ shader

Hook: “เมื่อคนหนึ่งคนเล็กกว่าเครื่องจักรทั้งถนน”

Headline: “RF-01 — สร้างฉากจากเฟรมจริง ก่อนลงสี”

Caption: “ภาพร่าง 3D เพื่อทดสอบรูปทรงและกล้องจากวิดีโออ้างอิงของโครงการ ยังไม่ใช่งานอนิเมะฉบับสมบูรณ์”

Storyboard: มุมเดียวสัมพันธ์กับเฟรมต้นแบบ → hold ให้เทียบ → lateral parallax เล็กน้อย → hold เพื่อเห็น depth

Prompt กำกับ geometry: “ยึดเฟรม 3596 เป็นหลัก เก็บชุดกระบอกสูงด้านซ้าย กล่องแขวนเหนือช่องเปิด รถขนาดใหญ่ทางขวา คนตัวเล็กกลางล่าง รถครอปมุมซ้าย และตึกระยะไกล คง 16:9 ใช้รูปทรงสามมิติและสีเทา ไม่ใส่ภาพแปะ ไม่เพิ่มฉากหุ่นรบ ไม่เพิ่ม anime shader ก่อนตรวจองค์ประกอบ”

CTA ตรวจรับ: “เปรียบเทียบตำแหน่ง รูปทรง และสเกลกับเฟรมต้นฉบับก่อนพิจารณาสีและเส้น”
