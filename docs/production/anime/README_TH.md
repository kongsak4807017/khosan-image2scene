# KHOSAN Anime Scene Profile V1 — Engineering & Production Package

วันที่จัดทำ: 27 พฤศจิกายน 2026

**เป้าหมาย:** เพิ่มภาษาภาพอนิเมะให้โลก Procedural 3D ของ Image2Scene เดิม โดยไม่ทำลาย geometry, collider, PBR, Weave workflow และระบบตรวจหลักฐานเดิม

**สถานะของชุดนี้: เอกสารออกแบบ + implementation plan + CPU reference code ที่ทดสอบได้ ไม่ใช่ renderer อนิเมะที่ติดตั้งและตรวจภาพแล้ว**

คำขอเจ้าของ: บันทึกรายละเอียดทั้งหมดลง GitHub รวมถึงระดับ coding เพื่อให้ AI/นักพัฒนารับช่วงไปใช้จริงได้ ชุดนี้จึงแยกสิ่งที่ตรวจพบในซอร์ส สิ่งที่ออกแบบใหม่ โค้ดตัวอย่าง และเกณฑ์เปิดใช้จริงออกจากกัน

## อ่านตามลำดับ

| ไฟล์ | ใช้ตัดสินใจ/ลงมือเรื่องใด |
|---|---|
| [01_SOURCE_AUDIT_TH.md](01_SOURCE_AUDIT_TH.md) | หลักฐานต้นทาง ข้อจำกัด และฐานซอร์สที่ตรวจ |
| [02_ARCHITECTURE_TH.md](02_ARCHITECTURE_TH.md) | ขอบเขตระบบ จุดเชื่อมไฟล์ ข้อมูล หน่วย ID และการรักษาระบบเดิม |
| [03_RENDERER_GLSL_TH.md](03_RENDERER_GLSL_TH.md) | Render graph, G-buffer, cel/paint/ink, GLSL และ lifecycle |
| [04_TIMELINE_AND_ADAPTER_TH.md](04_TIMELINE_AND_ADAPTER_TH.md) | API, deterministic time, camera, motion, native bridge และ capture |
| [05_QA_ACCEPTANCE_TH.md](05_QA_ACCEPTANCE_TH.md) | Tests, visual review, 7 gates, performance, regression และ release |
| [06_ART_AND_PILOT_TH.md](06_ART_AND_PILOT_TH.md) | Shape Bible, Color Script, storyboard, prompt, hook และ pilot |
| [07_AGENT_HANDOFF_TH.md](07_AGENT_HANDOFF_TH.md) | คำสั่งรับช่วง ขอบเขตทีม วิธีรายงาน และจุดเริ่มรอบถัดไป |
| [Implementation Plan](../../superpowers/plans/2026-11-27-anime-scene-profile.md) | งาน ANM-00–ANM-12 พร้อมไฟล์/API/test/เกณฑ์ปิดงาน |
| [reference/](reference/) | โค้ด CPU reference, fixture, schema และ validator |
| [VALIDATION.json](VALIDATION.json) | ผลตรวจของชุดเอกสารและ reference เท่านั้น |

## สิ่งที่ใช้ได้ทันทีในชุดนี้

ต้องมี Node.js 22+ สำหรับ reference tooling ไม่ได้เปลี่ยน version requirement ของ production renderer เดิม รันจาก repository root:

```bash
node --test docs/production/anime/reference/contract.test.mjs
node docs/production/anime/reference/validate.mjs
node docs/production/anime/reference/validate.mjs docs/production/anime/reference/pilot.contract.json
```

validator เป็น read-only ไม่สร้างฉาก ไม่เรียกเครือข่าย ไม่เขียนไฟล์ production ผลที่ถูกต้องคือ `REFERENCE_CONTRACT_VALID` พร้อม `production_ready: false` และ `renderer_executed: false` คำว่า valid หมายถึงข้อมูลตัวอย่างถูกต้อง ไม่ใช่ภาพผ่านตรวจรับ

`pilot.contract.json` มี `binding_status: UNBOUND_DESIGN_FIXTURE` ชื่อ `Door`, `Wood`, `Wide_A` เป็นชื่อออกแบบสำหรับทดสอบสัญญา ไม่ใช่คำรับรองว่ามี resource ชื่อนี้ใน Training Lodge แล้ว ต้อง bind กับ inventory จริงตาม ANM-01/ANM-02 ก่อนเรนเดอร์ ห้ามเปลี่ยน flag อย่างเดียวแล้วอ้างว่าเชื่อมแล้ว

## สิ่งที่ยังไม่ได้ติดตั้ง

- Anime MRT/ink/paint passes ใน production WebGL2
- Native Oriverse anime material adapter
- Character Studio rig/action integration หรือการเปลี่ยนสถานะ P1–P6
- คลิป pilot, ภาพ GPU, visual acceptance และผล performance บน Windows ของเจ้าของ
- CI workflow, scheduled task หรือ background rendering ใหม่

ไม่มีการเพิ่ม dependency หรือแก้ runtime ของระบบเดิมในงานเอกสารนี้ ไม่ใช้ `THREE.MeshToonMaterial` มาแทน raw WebGL2 ทั้งระบบ

## แกนตัดสินใจ

1. ใช้ Scene Master เดิม มี `realistic` และ `anime_painted_v1` เป็นคนละ rendering profile
2. ใช้ One Sweep เป็นกรณีศึกษาด้าน passes/production contract, The Last Page ด้านรอยพู่กัน, Noroi / Iwai ด้านการแสดง ไม่คัดลอกโลกหรือฉากเฉพาะเรื่องมาเป็นระบบกลาง
3. Shape → มวลสี → แสง → เส้น/รอยสี → temporal stability → interaction → reuse ต้องผ่านตามลำดับ ไม่ใช้ texture หรือ bloom กลบรูปทรงที่ยังไม่ผ่าน
4. หลักฐานภาพต้องมาจาก target renderer ที่ระบุชัด ภาพ concept, software tests, WebGL2 preview และ native Oriverse เป็นหลักฐานคนละประเภท
5. ไม่มีคำรับรองความเทียบเท่าต้นแบบจนมี multi-view และคลิปจริงที่ตรวจแบบ blind review

## ฐานซอร์สและการใช้ร่วมกับแผนเดิม

ฐานที่ตรวจ: `9c9ebf7a805240c4f683c3c911efdd596e123d4a` บน `main` ของ repository นี้ อ่าน [AGENTS.md](../../../AGENTS.md), [production_harness.contract.json](../production_harness.contract.json) และ [MASTER_ROADMAP_TH.md](../MASTER_ROADMAP_TH.md) ร่วมด้วย

ชุดนี้เป็น extension ของกองถ่าย 16 ขั้นเดิม ไม่ใช่ระบบ orchestration ใหม่ กฎ zero photo overlay, Weave cm/Z-up, local-coordinate masks, preservation ของ Heitz/FS_DETAIL/tVol/tSh และ zero unseen approval ยังคงเดิม

## จุดเริ่มลงมือ

เริ่ม ANM-00: สร้าง baseline จาก Training Lodge บนเครื่องเป้าหมาย เก็บ build hashes และภาพหลายมุม แล้ว ANM-01/02 สำหรับ schema และ deterministic adapter ก่อนแก้ shading ไม่เริ่มด้วยหนังเต็มหรือสร้างตัวละครใหม่

ถ้าเครื่องเป้าหมายไม่พร้อม ให้ทำเฉพาะงานเอกสาร/CPU tests ที่ตรวจได้ และลงสถานะ GPU/Visual ว่า `PENDING_EVIDENCE` ห้ามปิดงานแทนด้วยข้อความว่า compile ผ่าน
