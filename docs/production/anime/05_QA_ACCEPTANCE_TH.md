# 05 — QA, Acceptance, Benchmark และ Evidence

## 1. สถานะที่อนุญาตให้รายงาน

SOURCE_INSPECTED = อ่านซอร์สเฉพาะส่วนที่ระบุ; REFERENCE_TESTED = CPU example ผ่าน tests; GPU_COMPILED = shader/link/FBO ผ่านบน environment ที่บันทึก; VISUAL_REVIEWED = เปิดดูภาพจริง; PRODUCTION_VERIFIED = gates ครบสำหรับ target/revision นั้น

ห้ามใช้สถานะหนึ่งแทนอีกสถานะ ชุดเอกสารนี้มี source audit และ reference tests เท่านั้น ไม่มี GPU/visual/master acceptance

## 2. Reference checks ที่รันได้ตอนนี้

```bash
node --test docs/production/anime/reference/contract.test.mjs
node docs/production/anime/reference/validate.mjs
```

ครอบคลุม malformed fields, shot gaps/overlaps/duplicates, bounds, phase ของ on-twos ที่ cut เฟรมคี่, rational FPS, seek ย้อนลำดับ, event reset, coordinate mapping, 24-bit packing, stateless RNG, exact role override, unsupported target และ gate-policy fail closed

JSON Schema ตรวจรูปแบบ ส่วน contract.mjs ตรวจข้อสัมพันธ์ข้าม field เช่น shot coverage และ fps ratio ต้องรันทั้งสองชั้นเมื่อเพิ่ม production schema

`assessGates` ไม่อ่าน disk และไม่ยืนยันว่า evidence มีจริง จึงคืน `artifacts_verified: false` เสมอ ค่า `policy_ready: true` หมายถึง metadata ผ่านเงื่อนไขเชิงโครงสร้างเท่านั้น ต้องมี trusted verifier เปิดไฟล์ คำนวณ SHA-256 และตรวจภาพก่อนปล่อยงาน

## 3. Production test matrix ที่ต้องเพิ่ม

| Test ID | Input/condition | Expected |
|---|---|---|
| CT-01 | unknown/duplicate material or part bindings | fail พร้อม IDs ที่แก้ได้ |
| CT-02 | profile เปลี่ยนโดย geometry ไม่เปลี่ยน | geometry/collision hash คงเดิม |
| TM-01 | frame 72/73/74 ที่ odd cut | shot/pose phase ถูก ไม่มีสะสม state |
| TM-02 | sequential vs reverse vs shuffled seek | FrameState เท่ากันใน tolerance ที่ล็อก |
| GB-01 | IDs 1,2049,65535,65536,0xabcdef | GPU readback ถูกทุก pixel ใน interior |
| GB-02 | non-uniform scale/rotated object | normals/inverse-transpose ถูก |
| GB-03 | missing float extension/incomplete FBO | strict error ไม่ silent LDR |
| PA-01 | foreground มือหน้าผนัง painted | ไม่ดึงสีผนังข้าม silhouette |
| IN-01 | same mesh changing distance/output scale | ink output-pixel width อยู่ในช่วงที่อนุมัติ |
| IN-02 | backface normal, sky depth clear | ไม่มี NaN/halo/black frame |
| CO-01 | gray ramp + known palette | output transfer ครั้งเดียว |
| MT-01 | slow orbit/door motion | stroke ไม่ไหลและ ink ไม่กระพริบเกินเกณฑ์ |
| IX-01 | planted feet/hand prop contact | world contact ตาม tolerance ทุก frame |
| IX-02 | instanced and skinned geometry | coverage ไม่ถูกข้ามโดยไม่รายงาน |
| LC-01 | resize, dispose, context restore | ไม่ leak และ redraw state เดิมได้ |
| CP-01 | interrupted frame capture/resume | ไม่ผสม revisions หรือหายเฟรม |
| CP-02 | audio longer than picture | block mux approval ไม่ trim เงียบ |
| RV-01 | แก้แสง s03 | s01/s02/s04 ไม่ stale เว้นแต่ shared dependency เปลี่ยน |
| RV-02 | แก้ global profile | ทุก dependent shot stale |
| EV-01 | receipt อ้าง PNG ที่ไม่มี/sha ผิด | reject แม้ status VERIFIED |
| EV-02 | evidence จาก software GPU แต่ target native | reject target mismatch |

## 4. Baseline และ ablation

ล็อก commit, geometry/collision hashes, camera, seed, FPS, size และ browser/GPU ก่อนรัน variants:

A=realistic เดิม; B=cel only; C=cel+ink; D=cel+surface strokes; E=selective paint; F=approved atmosphere/grade

ทุก variant ต้องมีภาพเดียวกันหลายมุมและ time-strip ชุดเดียวกัน ถ้าเปลี่ยน shape ให้สร้าง baseline revision ใหม่ ไม่อ้างว่าผลดีขึ้นเกิดจาก shader อย่างเดียว

## 5. Visual review แบบมีหลักฐาน

ภาพนิ่งขั้นต่ำ: wide front, oblique, reverse, hero prop close-up, near foliage occlusion และ debug views ของ ID/normal/depth/role

Motion review: คลิปกล้องเคลื่อนช้า, ช็อตเปลี่ยนมุม, prop เปิด/ปิด และ character contact เมื่อมีตัวละคร ดูที่ขนาดเต็ม 1:1 และขนาดมือถือ ไม่เลือกเฉพาะเฟรมสวย

Blind comparison: ปิดชื่อ model/engine และสุ่ม A/B ให้ผู้ตรวจประเมิน form, composition, palette, ink, material coherence, temporal stability และ storytelling แยกคะแนนแต่ละด้าน กำหนดจำนวนผู้ตรวจและ rubric ก่อนใช้คำว่าเทียบเท่า

ค่า similarity เปรียบเทียบได้เฉพาะ registered reference ที่จับคู่มุม/ขอบเขตได้ ตาม AGENTS.md ให้ใช้หลาย metric ไม่ใช่ MSE เดี่ยว เป้าหมาย 95–98% เดิมไม่ใช่ universal anime aesthetic score; อย่าเทียบภาพ realistic กับ anime แล้วใช้คะแนนลดลงเป็นเหตุปัดตกโดยไม่กำหนด style reference

## 6. Threshold policy

ค่าต่อไปนี้เป็น proposed engineering starting budgets ต้องเก็บเป็น configuration และ owner approve ก่อน release:

- frame repeat check: exact state equality สำหรับ CPU; same-environment raster comparison ใช้ configured pixel tolerance ไม่รับประกันทุก GPU
- hero grounded foot drift: <= 0.5 cm ระหว่าง declared planted interval; ground penetration <= 0.2 cm; source unit canonical cm
- camera/solid penetration: zero detected violations ใน full frame set ของ pilot; report algorithm/coverage ไม่กล่าวว่า mathematical proof
- no unexpected visibility pop ในช็อตต่อเนื่อง; intentional cuts/effects ต้องอยู่ exception registry พร้อมเหตุผล
- preview target เริ่ม 24fps budget 41.67ms p95 ที่ 1920×1080 บนเครื่องที่ระบุ; ไม่รวม offline render เป็น realtime claim
- GPU errors/uncaught JS errors: zero; shader/program/FBO failures: zero

Art quality ไม่ผ่านเพียงเพราะ numerical thresholds ผ่าน ผู้ตรวจต้องระบุ frame, expected, observed และ evidence ตาม contract เดิม

## 7. Seven gates ใช้ของเดิม

| Gate | Anime evidence |
|---|---|
| Source | source/reference/license records, current input/build hashes, reviewed design authority |
| Shape | silhouette, multi-view geometry, dimension/support validation |
| Surface | cel/paint/ink/normal/ID/color debug + hero crops |
| Motion | full timeline, repeated seek, time-strips, temporal artifact review |
| Interaction | contact traces + frames, collider coverage, camera/mesh checks |
| Performance | environment-tagged timings, resolution, memory estimates and actual measured behavior |
| Revision | fingerprints, dependency invalidation, baseline preservation, change scope |

Motion/Interaction เป็น N/A - Static Scene ได้เฉพาะงาน static จริง การมีประตูเคลื่อนหรือกล้องเคลื่อนต้องประเมิน scope ของ motion ไม่ปิด N/A เพื่อข้ามตรวจ

Receipt ตาม `production_harness.contract.json` ต้องมี gate_id/status/scope_ids/revision/reviewer/checked_at/evidence/checks/open_issues หลักฐาน frame ต้องมี path, sha256, build_sha256, scope_ids, camera_id, frame_or_pose, runtime, resolution, quality_profile

## 8. Trusted evidence verifier ที่ต้องพัฒนา

- Resolve evidence paths ภายใต้ approved run root; ปฏิเสธ traversal/escape และ symlink ที่ออกนอก root
- เปิดไฟล์จริงและเทียบ SHA-256, ขนาด, format, dimensions; ไม่ยอมรับเพียงไฟล์ชื่อ .png
- เทียบ renderer/quality/build/frame กับ receipt และ locked manifest
- ตรวจ artifacts set ครบ (จำนวนเฟรมไม่เท่ากับจำนวนไฟล์อะไรก็ได้ในโฟลเดอร์)
- ตรวจ reviewer receipt ว่า scope/revision ปัจจุบันและไม่มี blocking issue
- ใช้ fixture synthetic hashes ใน unit tests เท่านั้น ห้ามใส่ลง production receipt

## 9. Performance evidence

บันทึก OS/browser/version, hardware or software renderer, GPU/driver ถ้าอ่านได้, resolution/internalScale, triangle/draw counts, texture targets และ configuration ทำ warmup ก่อนเก็บอย่างน้อย 240 measured frames ของ pilot

แยก CPU evaluation ms, submission ms, GPU timer เมื่อ extension รองรับ และ capture/encode wall time รายงาน median/p95/max พร้อม sample size ไม่เทียบ headless screenshot ms กับ GPU draw ms

ID-preserving batching, cached brush textures, derivative LOD และ bounded filter radius ต้อง optimize หลัง approved appearance; ก่อน/หลัง optimization ต้องใช้ geometry/camera/frame set เดียวกัน

## 10. Existing regression commands (ต้องรันบน checkout จริงก่อน runtime merge)

```bash
python -B -m unittest discover -s movie2scene/tests -q
python -B -m unittest discover -s tests -q
python -B -m movie2scene.weave_facade --object-plan movie2scene/examples/training_lodge.object-plan.json --out-dir workspace/runs/anime_baseline
python -B -m movie2scene.verify_weave_facade workspace/runs/anime_baseline --browser-channel chrome
```

คำสั่งเหล่านี้เป็นของ baseline ที่พบใน repository ไม่ใช่ผลรันของงานเอกสารนี้ หลังแก้ runtime ต้องเพิ่ม anime tests และ native checks ที่ target รองรับ แล้วรายงานทุก failure รวม failure เดิมที่ไม่เกี่ยวกับงานด้วย

## 11. Release gate

Release allowed เฉพาะ target ที่ระบุซึ่งมี source/frame/audio/build linkage ครบ, gates ผ่าน, baseline regression ไม่เสีย, scene ที่สองใช้ระบบเดิมได้ และมี approved pilot clip

ไม่ release เพียงเพราะ reference tests ผ่าน ห้ามยกข้อมูล `VERIFIED` จาก previous run มาใช้ถ้า profile/geometry/camera เปลี่ยน และห้ามนับภาพ concept เป็น target render
