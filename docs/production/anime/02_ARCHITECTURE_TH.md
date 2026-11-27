# 02 — Architecture, Data Contracts และ Integration Map

## 1. Architecture decision

เลือก additive render profile บน raw WebGL2 เดิม ไม่สร้าง Studio อีกตัว ไม่เปลี่ยน geometry compiler ทั้งชุด และไม่ให้ Python plate renderer กลายเป็น source of truth ของโลก

```text
Reference / Blueprint / Object Plan
              ↓
Weave source → compile_facade → Parts / IDs / Colliders / Support
              ↓                         ↓
        Realistic profile         Anime profile sidecar
              ↓                         ↓
           PBR path       Cel geometry → Paint → Ink → Atmos/FX → Output
              └──────── same Scene Master / Timeline ────────────┘
                                  ↓
                       Capture → Seven gates → Release
```

Python ทำหน้าที่ authoring/validation/build orchestration; JavaScript ทำ deterministic evaluation และ WebGL2 passes; GLSL ทำ surface/light/post; existing Harness รับ artifact receipts ไม่สั่ง shader ผ่านข้อความลอย ๆ

## 2. Invariants

- Authoring: centimeters, Z-up, +X forward, +Y left, bottom_center
- GL: meters, Y-up; `gl = [x_cm*.01, z_cm*.01, -y_cm*.01]`
- เก็บ geometry/collision hashes เดิมในการทดสอบ shader A/B; shape redesign เป็น revision แยก
- Preserve FS_DETAIL, Heitz variance-preserving blending, tVol, tSh และ realistic path
- No photo overlays, screen-space reference-image blending หรือ camera-facing image ที่ใช้หลอกว่าเป็นฉากต่อเนื่อง
- Stylized texture บน geometry จริงทำได้ แต่ต้องมี coordinate/LOD/occlusion ที่ตรวจได้
- ไม่มีการเปลี่ยน voice, audio timing หรือสร้าง character ใหม่เพราะเพิ่ม render profile
- `compile`, `tests pass` และ `image seen` เป็นคนละสถานะ

## 3. Proposed module boundaries (ยังไม่ได้สร้าง runtime modules เหล่านี้)

| Path | Responsibility / public interface |
|---|---|
| movie2scene/anime_profile.py | validate_profile(raw: dict) -> dict; bind_style(parts: list, raw: dict) -> dict |
| movie2scene/anime_preview.py | build_anime_preview(object_plan_path, profile_path, shot_plan_path, out_dir) -> receipt |
| pipeline/anime/contract.mjs | validated immutable runtime configuration |
| pipeline/anime/clock.mjs | evaluateFrame(contract, frameIndex) -> FrameState |
| pipeline/anime/targets.mjs | allocateTargets(gl, width, height, quality) -> TargetSet; disposeTargets() |
| pipeline/anime/surface.glsl | local-coordinate stroke + cel lighting; ไม่เก็บ timeline state |
| pipeline/anime/paint.glsl | selective masked filtering; ไม่มี geometry/ID mutation |
| pipeline/anime/ink.glsl | silhouette/structural edges; data buffers read-only |
| pipeline/anime/output.glsl | exposure/grade + output transfer exactly once |
| pipeline/anime/adapter.mjs | binds actual draw ranges, camera, time, state restoration and capture |
| movie2scene/verify_anime_preview.py | browser check + captures + factual receipts; ไม่ auto-approve art |

ชื่อและ signatures นี้เป็นสัญญางานในแผน ไม่ใช่ API ที่เรียกได้แล้ว ส่วนที่รันได้ตอนนี้อยู่ใน `docs/production/anime/reference/` เท่านั้น

## 4. จุดเชื่อมกับไฟล์เดิม

### weave_facade.py

เริ่มจาก sidecar เพื่อลดผลกระทบต่อ source/hash เดิม: `anime_profile.json` และ `shot_plan.json` อยู่ข้าง `facade.weave.json` ไม่เติม style fields ลง schema façade เดิมโดยไม่มี tests

`compile_facade` ยังคงเป็นแหล่ง parts และ ID เพียงแห่งเดียว `bind_style` เพิ่ม table ที่อ้าง `owner`, `id`, `material`, `slot` แต่ไม่คำนวณ pick IDs ใหม่

`build_anime_preview` ใช้ build_facade สร้าง baseline ใน run directory ใหม่ จากนั้นจัด anime artifact แยกชื่อ ไม่ overwrite baseline `facade.html` ที่ใช้เทียบ ผลลัพธ์ต้องมี `baseline_build_sha256`, profile/shot hashes และ generated-code hash

### _weave_facade_renderer.js

รักษา 14-float/56-byte vertex layout ในระยะแรก ใช้ per-draw uniforms สำหรับ object_pick, part_pick, material slot และ style role แยกจาก vertex buffer

Existing ID view วาด semantic color ผ่าน `setWeaveIdPass`; Anime G-buffer เป็นคนละการใช้งาน ห้ามตีความว่าการมี ID screenshot หมายถึง main render มี MRT ข้อมูลครบแล้ว

เมื่อ optimize batching ภายหลัง ต้องส่ง ID และ role ต่อ instance หรือแยก draw buckets ที่ preserve semantics ห้ามรวมแล้วทุกชิ้นกลายเป็น object เดียว

### _map_scene_webgl2_template.html

ใช้ anchor จากซอร์สจริง: SCENE_CFG, renderTimeSec, renderFrame, resizeTargets และ exported window controls ให้ film mode เรียก absolute-time evaluation ก่อน renderFrame โดยปิดการเปลี่ยน state จาก interactive RAF/keyboard ระหว่าง capture

ให้ builder embed module/shader contents ด้วย explicit insertion points หากต้องเก็บ standalone/Zero-CDN ไม่ใช้ global regex ที่อาจลบ brace หรือเปลี่ยนทุก occurrence ตรวจ insertion count = 1 และ node syntax check หลัง emit

### art_director_harness.py

เพิ่ม anime evidence เป็น extension ของ gate เดิม ไม่ลดเกณฑ์เดิม และไม่ใช้การค้น token เช่น `anime` หรือชื่อ shader เป็นหลักฐานการทำงานจริง

## 5. Data layers

| Artifact | Authority | สิ่งที่เก็บ |
|---|---|---|
| scene source | geometry | dimensions, definitions, instances, support/collision |
| bound style profile | look | role per actual part, shade/ink/paint parameters |
| shot plan | direction | frame ranges, camera tracks, look keys, acting cues |
| frame state | evaluation | absolute frame/time, camera, transforms, visibility, events |
| build receipt | provenance | commit/hash/input/target/version relationships |
| gate report | verification | inspected evidence, revision, scope, result, issues |

อย่าให้ frame state เขียนกลับ scene master หรือเปลี่ยน style lookup ระหว่าง seek

## 6. Style role registry V1

| ID | Role | Default intent |
|---|---|---|
| 0 | reserved/background | ไม่ใช่ object ที่ author ได้ |
| 1 | painted_environment | รอยสีบนผิว; ink เฉพาะ silhouette/โครงสำคัญ |
| 2 | cel_character | หน้าตา/มือคม; ไม่ผ่าน paint blur |
| 3 | hero_prop | ป้าย/ลูกบิด/พร็อพสำคัญไม่สูญรายละเอียด |
| 4 | foliage_mass | อ่านใบเป็นกลุ่ม; หลีกเลี่ยงเส้นดำทุกใบ |
| 5 | sky_atmosphere | ไม่มี silhouette noise จาก sky clear |
| 6 | graphic_fx | stylized effect; transparency policy แยก |

Resolution ของ role: explicit part override → object override → material mapping → fail with unmapped part list; ไม่มี silent fallback ทำให้ตัวละครกลายเป็น painted background

CPU reference รองรับ object → material สองชั้นเท่านั้น Part-level override เป็น ANM-01 extension ต้องเพิ่ม schema/tests ก่อนใช้งาน ระบุความต่างนี้ใน handoff ห้ามอ้างว่าครบแล้ว

## 7. IDs และหน่วย

Source compiler ใช้ 24-bit pick IDs; ใช้ RGB8 bytes เก็บ ID โดย `R=(id>>16)&255, G=(id>>8)&255, B=id&255` ไม่ใส่ 24-bit ID เป็นค่าจำนวนเต็มใน half float

Zero เป็น clear/background; collisions และ duplicated mappings ต้อง fail ไม่ remap เงียบ ๆ เก็บ object กับ part แยก attachment material slots เดิมอยู่ 0–23; role ไม่ใช่ material ID

Position mapping ใช้ครั้งเดียวที่ bridge boundary สำหรับ directions/normals map axes โดยไม่คูณ scale แล้ว normalize สำหรับ arbitrary model transforms ให้ใช้ inverse-transpose normal matrix ไม่ใช้ position transform กับ normal

Object-local strokes ต้องระบุ rest/local coordinate ก่อน deformation; สำหรับ prop rigid ใช้ตำแหน่ง local ของ definition สำหรับ skinning ต้องทดสอบ rest coordinate ที่ไม่ยืด/ไหลผิดกับผิว

## 8. Feature activation และ rollback

Default = existing realistic path. New profile ต้อง explicit opt-in ผ่าน profile sidecar ที่ผ่าน binding; URL switch อย่างเดียวไม่เป็นหลักฐานว่า profile ถูกต้อง

Strict target ถ้าขาด MRT/float attachment/FBO completeness ต้องหยุดและออกรหัส capability failure ตัวเลือก LDR เป็น preview ที่ผู้ใช้เลือกอย่างชัดแจ้ง ไม่ลดคุณภาพมาสเตอร์เงียบ ๆ

Rollback: เปลี่ยน profile เป็น realistic และกลับ baseline build โดยไม่ revert geometry edits ของงานอื่น ห้าม checkout ทับ dirty working tree เพื่อย้อนโหมดภาพ

## 9. Reproducibility / cache

Job identity ใช้ fields ของ production_harness เดิม เพิ่ม profile hash, shot hash, target/runtime versions และ capture settings ใน input/tool versions; หลีกเลี่ยง global cache key ที่ไม่รวม revision

Cache scope แยก geometry, baked surface, shot lighting และ final frame เปลี่ยนแสง s03 ทำให้เฉพาะ downstream ของ s03 stale เว้นแต่แก้ shared style/scene; shared edit ต้อง invalidate ทุก dependent shot

Canonical bytes ที่ใช้ SHA-256 ต้องสร้างจากผู้เขียนเดียวและส่ง bytes/hash ให้ renderer อย่าให้ Python/JS serialize floating-point ใหม่คนละแบบแล้วคาดว่า hash จะตรงเอง

## 10. Non-goals ของ V1

ไม่มี AI image/video generation runtime, ไม่มี train model, ไม่มี RAG ใหม่ที่ยังไร้ taxonomy, ไม่มี singing synthesizer, ไม่มี forced Three.js migration และไม่มี native Oriverse claim จนมี adapter/capability/render evidence ของ target นั้น
