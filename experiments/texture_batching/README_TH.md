# TB-01 / TB-02 — Native WebGL2 A/B Integration

อัปเดต 27 พฤศจิกายน 2026 · PR #1 · **เชื่อมกับสำเนา renderer เดิมแล้ว ไม่ใช่แค่ shader helper**

## ขอบเขตที่ทำแล้ว

`prepare_ab.py` รับ HTML ที่สร้างจาก Image2Scene native template แล้วสร้างชุดทดลองในโฟลเดอร์ใหม่:

| ชุด | ความหมาย |
|---|---|
| `original.html` | ต้นฉบับตรงทุกไบต์ ไม่ instrument |
| `baseline.html` | shader เดิม + ตัวเก็บ profiling; ใช้พิสูจน์ว่าการเพิ่ม collector ไม่เปลี่ยนภาพ |
| `tiled.html` | เพิ่ม albedo แบบปูซ้ำ เป็น control |
| `stochastic.html` | ใช้ albedo ผืนเดียว/seed เดียวกัน แต่ sample แบบ triangular stochastic |

ทั้งสามชุดทดลองใช้ Geometry, กล้อง, เวลาใน animation, Scene seed, Film Grade, แสง, Collider และความละเอียดเดียวกัน โดยตรวจ SHA-256 ของ source, buffer uploads จริง และ state ก่อนเปรียบเทียบ ไม่ใช้จำนวน mesh เป็นหลักฐานแทนข้อมูลจริง

**ไม่ได้แก้ production template หรือ main** เครื่องมือทำงานกับสำเนา HTML แบบ opt-in เท่านั้น ถ้า source ไม่ตรง anchor ที่รู้จักจะปฏิเสธ ไม่เดา patch และไม่ทับโฟลเดอร์ผลเดิม

### TB-01: Native collector
`tb_profiler.mjs` เก็บ Draw Calls ที่เกิดจริงผ่าน WebGL draw methods แยก main/ID/shadow/rays/bloom/composite; แยก CPU submission time ออกจาก rAF interval; optional GPU queries เป็น asynchronous ไม่มี `gl.finish`/pixel readback ระหว่าง timing

ถ้าไม่มี GPU timer ให้ `null/UNAVAILABLE` ไม่แทนด้วย CPU เวลา; disjoint invalidates pending และ active-frame query; cap records/queries; คืน native methods เมื่อ dispose โดยไม่ทับ instrumentation ของผู้อื่น

### TB-02: Albedo-only shader integration
`prepare_ab.py` เชื่อม GLSL เข้ากับ **FS_SOLID เดิม** ผ่าน sampler แยกสำหรับ albedo ไม่ตีความช่อง slope/height ของ `tD` เป็นสี รักษา FS_DETAIL, Heitz, tVol/tV, tSh, shadows, normals, roughness และ semantic-ID path เดิม

เปิดเฉพาะ outdoor ground material 0 และ stone/path 6; ลายไม้, แผงโซลาร์, ใบไม้, normals ยังไม่เปลี่ยน เนื้อสีที่ใช้ทดสอบเป็น **authored procedural tile** ไม่ใช่วัสดุที่กู้คืนจากภาพจริง และ variance compensation นี้ยังไม่ใช่ full histogram-preserving Heitz synthesis

## คำสั่งใช้งานจริง

รันจาก root repository ใน environment ที่มีสิทธิ์เปิด browser:

```powershell
# ใช้ฉากที่มีอยู่แล้ว; ต้องเลือก output ใหม่ทุกครั้ง
python experiments/texture_batching/prepare_ab.py `
  --scene "C:/PATH/TO/loc_00_scene.html" `
  --out-dir "workspace/tb-joni-run01/bundle" `
  --width 720 --height 1280

python experiments/texture_batching/run_ab.py `
  --directory "workspace/tb-joni-run01/bundle" `
  --out-dir "workspace/tb-joni-run01/evidence" `
  --poses 0,1 --warmup 60 --samples 300
```

`--poses` ต้องอยู่ในมุมที่ฉากมีจริง สำหรับ Joni ที่มีสอง reference ใช้ 0,1 ไม่เรียกหก reference ที่ไม่มี คำสั่งนี้ **ไม่ใช่การลงทะเบียน `/boost` ในเมนูแชต** และไม่ติดตั้ง engine ใหม่

ถ้ายังไม่มีฉาก ใช้ pilot ที่มีอยู่ใน repo:

```sh
python -B -m movie2scene.weave_facade --object-plan movie2scene/examples/training_lodge.object-plan.json --out-dir workspace/tb-lodge/native
python experiments/texture_batching/prepare_ab.py --scene workspace/tb-lodge/native/facade.html --out-dir workspace/tb-lodge/bundle --width 360 --height 640
python experiments/texture_batching/run_ab.py --directory workspace/tb-lodge/bundle --out-dir workspace/tb-lodge/evidence --poses 0,1,2,3,4,5 --warmup 60 --samples 300
```

ใช้ dependencies เดิม `requirements.txt` และ `python -m playwright install chromium` ใน environment แยกที่ได้รับอนุญาต `--software-renderer` มีไว้สำหรับ Linux CI เท่านั้น ผล SwiftShader **ไม่ใช่** FPS ของ Intel Graphics หรือ GPU ผู้ใช้ อย่าใช้ browser flag เพื่อเลี่ยงนโยบายเครื่องที่ห้าม browser automation

## ผลลัพธ์และการตรวจรับ

`run_ab.py` สร้าง:
- ภาพ native render และ Semantic-ID ทุก variant/pose พร้อม SHA-256
- `ab_board.jpg` เทียบ baseline / tiled / stochastic โดยรักษา 9:16
- `evidence.json`: source/geometry/camera/settings hashes, native runtime/device, per-pass draw calls, CPU/GPU timings, errors และ image deltas
- `harness_handoff.json`: ส่งหลักฐานเข้าสู่ **Art Director Harness เดิม** แต่ไม่ทำเครื่องหมาย VERIFIED ให้เอง

เงื่อนไข engineering fail-closed: original vs baseline ต้องตรงทุกพิกเซล, Semantic-ID ทุกชุดต้องตรง, Geometry/state/seed/settings/texture controls ต้องตรง, source files ต้องตรง hash และไม่มี JS/WebGL error

นี่คือ **engineering compatibility** ไม่ใช่การรับรองว่าดูสวยขึ้นหรือเหมือนวิดีโอต้นฉบับ ค่า image delta เป็นความต่างจาก baseline ไม่ใช่ fidelity score

ในการทดลอง A/B ต้องไม่รัน optimizer ที่เปลี่ยนกล้อง/Geometry ระหว่างคู่เทียบ หลังเลือก candidate แล้วจึงให้ optimizer + 8-round Harness + visual critic เดิมตรวจต่อด้วย reference จริง, orbit, temporal shimmer, GPU budget และผู้ตรวจภาพ

## ผลที่ทดสอบแล้วและสิ่งที่ยังเปิด

ผลที่รันจริงบันทึกแยกใน `INTEGRATION_VERIFICATION.json`; `VERIFICATION.json` เก็บหลักฐานรุ่น helper แรกเป็นประวัติ ไม่เอาผลเก่าไปนับเป็น native GPU proof

ทดสอบ unit/negative ผ่านบน Linux: 45 JavaScript + 14 Python. Native cloud smoke รุ่นแรกบน commit `f8ef175807f992462b06a5412beed2115cde223a` ผ่านที่ 360×640 / 2 views ใน GitHub Actions run `45941160422` มีภาพจริง, original/baseline pixel parity และ ID/geometry equality. Follow-up commit `66f4bf4478b8311b98eabe3cade376c6d6551b84` เพิ่ม disjoint regression, ID pass label, 360px six-view/720px smoke และ regression suites — **ผ่านแล้ว**: 6 มุมที่ 360×640 และ 2 มุมที่ 720×1280, zero JS/WebGL errors, regression `tests/` 10/10 และ `movie2scene/tests/` 40/40; ภาพจริงอยู่ใน Actions run `45941783374`, artifact `15173243081` (retention 7 วัน)

ยังไม่ปิด: Joni-specific source-reference QA (ไฟล์อยู่บน Windows ไม่อยู่ใน GitHub), target-device FPS/p95, dynamic orbit shimmer, full Art Director human surface approval, TB-03 batching, TB-04 chunk culling/LOD. **ไม่อ้าง 60 FPS หรือความคมดีขึ้นแล้ว**

## ทดสอบโค้ด

```sh
node --test experiments/texture_batching/tests/*.test.mjs
python -m unittest discover -s experiments/texture_batching/tests -p 'test_*.py' -v
```

GitHub Actions ใช้ runner ของ GitHub ไม่ต้องเปิด Windows ของเจ้าของ. ไม่มี scheduled task, ไม่แก้ P1–P6, ไม่ merge main, ไม่อัปโหลด Joni/เสียง/ตัวละคร/ภาพต้นฉบับ. ก่อน integrate บน Windows ต้องเทียบ unpushed source อีกครั้งและไม่ reset งานเดิม
