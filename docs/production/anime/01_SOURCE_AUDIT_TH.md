# 01 — Source Audit, Evidence Boundary และสิ่งที่นำมาใช้

## 1. แยกฐานข้อมูลสามประเภท

**SOURCE-DERIVED:** ข้อความ/โค้ดที่ตรวจได้จากเอกสารและ repository ต้นทาง

**DESIGN-PROPOSAL:** การตัดสินใจใหม่สำหรับ KHOSAN เช่น G-buffer layout, role IDs, thresholds และ task IDs ในชุดนี้ ไม่ใช่ข้ออ้างว่าต้นแบบใช้เหมือนกัน

**NOT VERIFIED:** ผล GPU, คุณภาพภาพเคลื่อนไหว, native capability, render time, ค่าใช้จ่าย และคำกล่าวว่าเทียบเท่า ที่ยังไม่ได้ทำซ้ำบนเครื่องเป้าหมาย

เอกสารที่เจ้าของส่งเป็นรายงานสังเคราะห์กรณีศึกษา ไม่ใช่หลักฐานทดลองแบบควบคุมหรือ peer-reviewed benchmark: [Google Doc ต้นทาง](https://docs.google.com/document/d/1jGGizysr5KjFDv8kZon178wixhoHwMlGtPyY4iJVQmo/edit)

## 2. กรณีศึกษาและขอบเขตที่ตรวจ

### One Sweep

แหล่งหลัก: [README](https://github.com/anstapnever/one-sweep/blob/main/README.md), [CONTRACT](https://github.com/anstapnever/one-sweep/blob/main/CONTRACT.md), [engine.js](https://github.com/anstapnever/one-sweep/blob/main/src/engine.js), [passes-env.js](https://github.com/anstapnever/one-sweep/blob/main/src/passes-env.js), [qa.mjs](https://github.com/anstapnever/one-sweep/blob/main/tools/qa.mjs)

ตรวจพบ render pipeline บน Three.js/WebGL2, ข้อมูลสี/normal/depth/ID, selective paint, ink, atmosphere และ grading มี shot contract, shared map/time และ geometry QA เป็นซอร์สจริง ไม่ใช่เฉพาะคำบรรยายบทความ

รายละเอียดที่ต้องไม่ขยายความเกินซอร์ส:

- README สรุป passes แต่ engine มี pass ย่อยและส่วนที่สืบทอดจากโครงการอื่น อย่าแปลงคำว่า six passes เป็นข้อบังคับว่า production ต้องมี GPU draw เพียงหกครั้ง
- qa.mjs ใช้ frame step, sampled vertices และข้าม InstancedMesh ตอนเก็บ meshes; ข้อกำหนด no clipping ไม่ใช่หลักฐานว่าได้ตรวจ collision ทุกชนิดอย่างสมบูรณ์
- การตรวจ body/world ที่เห็นในโค้ดไม่เท่ากับ continuous collision detection หรือ self-collision ของ rigged mesh ทุกกระดูก
- `gl_FragCoord` ปรากฏในรอยพู่กัน/ink pressure บางส่วน ความเสี่ยง screen-space swimming เป็นข้อสังเกตจากซอร์ส ต้องดูคลิปจริงเพื่อยืนยัน ไม่รายงานเป็นบั๊กที่เห็นแล้ว
- film-specific layouts, cameras, character models และ cues ต้องแยกออกจาก reusable engine

สิ่งที่ถ่ายโอนเป็นแนวคิด: per-material stylization, shot-level color script, exact timeline, geometry QA และวงจรดูภาพแล้วแก้เฉพาะจุด

### The Last Page

แหล่งหลัก: [README](https://github.com/ChetasLua/the-last-page/blob/main/README.md), [paint.py](https://github.com/ChetasLua/the-last-page/blob/main/lp/paint.py)

ตรวจพบการแยก paint/ink/camera/compositing กับช็อตของหนัง มี brush rasterization ที่ใช้ polyline, width, color, opacity และ label mask พร้อม seeded generation

คำว่าไม่ใช้ image files ใน brief หมายถึงไม่ใช้ภาพภายนอกเป็นวัตถุดิบ ไม่ได้แปลว่าระหว่าง build ห้ามมี generated plate/cache ภาพ

สิ่งที่ถ่ายโอน: ผิวต้องมี stroke design และขอบรอยสี ไม่ใช่ blur เพื่อปิดบัง form ส่วนระบบ cached plates เฉพาะกล้องไม่ควรย้ายมาเป็นโครงหลักของ Image2Scene ที่ต้อง orbit ได้อิสระ

### Noroi / Iwai

แหล่งหลัก: [README](https://github.com/ChetasLua/noroi-iwai/blob/main/README.md)

README แยก head3, hands, figure, ink, sumi, manga, FX และ shot modules ของแฟนฟิล์ม พร้อมงานเสียงจากโค้ด รายการโมดูลเป็นหลักฐานโครงสร้าง ไม่ใช่หลักฐานว่า anatomy/occlusion ถูกทุกมุม

สิ่งที่ถ่ายโอน: แยก head/hand/pose/action เป็นโมดูลและใช้ cue กลาง แต่ใช้ตัวละครต้นฉบับของ KHOSAN และ rig ที่ผ่านเกณฑ์ของเรา ห้ามสรุปสิทธิ์ในตัวละครจากสิทธิ์ใน source code

## 3. รายละเอียดการตรวจที่ทำซ้ำได้

ไฟล์ต้นทางที่อ่านในบทสนทนานี้มี Git blob IDs ดังนี้ (blob ID ไม่ใช่ commit ID):

| Repo / path | Blob SHA |
|---|---|
| one-sweep tools/qa.mjs | b8187fca3831258163509de4516419e2222b110b |
| one-sweep src/passes-env.js | fafcc8b23e6fd4eafc4675e4ae2220d11de081e4 |
| the-last-page lp/paint.py | a6e6411b756c44caf617cff37556d58fba6ebc82 |
| the-last-page README.md | bfe5309d3c4a2c5042c6f73a6e04ce7cb5eef737 |
| noroi-iwai README.md | 7f2621ea66f94679aaf1b25a83411662cea79811 |

ก่อนนำ upstream code มาใช้จริง ให้ pin upstream commit และบันทึก license/notice ของไฟล์ที่นำมา ไม่ใช้ `main` ลอย ๆ เป็น dependency ชุดเอกสารนี้ไม่ได้ vendor โค้ดจากสามโครงการและไม่อ้างว่าได้ตรวจทุกไฟล์หรือรันหนังทั้งหมดแล้ว

## 4. Source Audit ของ KHOSAN

Commit ที่ตรวจ: `9c9ebf7a805240c4f683c3c911efdd596e123d4a`

| ไฟล์/anchor | สิ่งที่ตรวจได้ | ขอบเขตที่ต้องรักษา |
|---|---|---|
| movie2scene/weave_facade.py: load_object_plan | แก้ material จาก catalog, ตรวจ reference hashes, authored scale | ไม่แทรก style field เข้า raw geometry source โดยไม่มี migration |
| _validate_source | ต้องมี object ครบ recipe classes, material slots 0–23, cameras 2–6 | ไม่อ้างว่า compiler เป็น arbitrary scene compiler แล้ว |
| compile_facade | part commands, geometry/collision hashes, support points | Anime ต้องใช้ commands ชุดเดียวกับ baseline |
| pick_id ภายใน compile_facade | SHA-derived 24-bit IDs; collision/zero ถูกปฏิเสธ | ห้ามยัด ID ตรง ๆ ลง half-float channel |
| build_facade | staging แล้ว publish receipt เป็นรายการสุดท้าย | anime build ต้องป้องกัน mixed revisions เช่นเดียวกัน |
| movie2scene/_weave_facade_renderer.js | Weave→GL conversion, per-part draw ranges, support probes, object/part ID views | อย่าเปลี่ยนหน่วย/แกนหรือสูญเสีย ID เมื่อ batching |
| pipeline/_map_scene_webgl2_template.html | raw WebGL2, 56-byte vertex, FS_DETAIL, tVol, tSh, film grade, interactive camera | ไม่ใช่ Three.js; ต้อง port algorithm ไม่ใช่ copy class |
| docs/production/production_harness.contract.json | 16 stages, 7 gates, job/evidence fields; status specification | อย่าถือว่าไฟล์ contract เท่ากับ orchestrator ทำงานอัตโนมัติครบแล้ว |

ซอร์สที่ตรวจไม่ยืนยันว่า Joni Village, TB-01–04 หรือ Character Studio P1–P6 อยู่ในสถานะใดบนเครื่องปัจจุบัน ต้อง audit โปรเจกต์เหล่านั้นแยก ไม่ประกาศปิดงานจากแผนนี้

## 5. ข้อสรุปที่ไม่ควรนำจากรายงานไปใช้เป็น guarantee

- ล็อก seed อย่างเดียวไม่รับประกัน bit-identical GPU output ทุกเครื่อง ต้อง pin browser, GPU/driver, resolution, shader versions และ render settings
- แก้แสงช็อตเดียวจะไม่กระทบช็อตอื่นเฉพาะเมื่อข้อมูลแสงเป็น shot-local จริง และไม่มี shared-state side effects
- ความคงที่ของ 3D geometry ไม่รับประกันคุณภาพ anatomy, acting หรือ character identity เชิงภาพ
- render time ของผู้สร้างไม่ใช่เวลาที่เครื่องเราใช้ และเวลาเรนเดอร์ไม่ใช่เวลาเขียน/ปรับศิลป์ทั้งหมด
- โมเดล coding รุ่นใดไม่ใช่ acceptance criterion; ไม่ต้องรอชื่อโมเดลจากข่าวลือ
- ภาพ concept สวยไม่พิสูจน์ว่า procedural renderer ทำรูปทรงและ motion ได้

## 6. Primary technical references สำหรับ implementation

- [WebGL2 drawBuffers](https://developer.mozilla.org/en-US/docs/Web/API/WebGL2RenderingContext/drawBuffers): routing ของ fragment outputs ขึ้นกับ framebuffer state
- [EXT_color_buffer_float](https://developer.mozilla.org/en-US/docs/Web/API/EXT_color_buffer_float): ต้องตรวจความพร้อมก่อนใช้ float color attachments
- [WebGL best practices](https://developer.mozilla.org/en-US/docs/Web/API/WebGL_API/WebGL_best_practices): limits, VRAM, FBO และการจัดการ resource
- [JSON Schema 2020-12](https://json-schema.org/draft/2020-12/json-schema-core): โครงสร้าง schema; กฎข้ามรายการยังต้อง semantic validation
- [Three.js Color Management](https://threejs.org/manual/en/color-management.html): ใช้ศึกษาแนวคิด ไม่ import Three.js เข้ามาโดยอัตโนมัติ

ค่าด้านศิลป์และ budget ในเอกสารถัดไปเป็น KHOSAN design defaults ที่ต้องปรับจากภาพจริง ไม่ใช่ค่าจาก paper หรือ benchmark ภายนอก
