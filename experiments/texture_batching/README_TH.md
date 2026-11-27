# Texture / Batching — GitHub-first experiment

วันที่เตรียม: 27 พฤศจิกายน 2026 · สถานะ: CPU_FOUNDATION / GPU_VISUAL_ACCEPTANCE_PENDING

## ขอบเขตที่ผู้ใช้ขอ
เตรียม TB-01 + TB-02 บน GitHub ขณะเครื่อง Windows ปิดอยู่ โดยรักษา Custom WebGL2 และ Harness เดิม ไม่เปลี่ยน renderer เป็น Three.js ไม่แตะ P1–P6 ไม่ merge main ไม่แก้ scene/master/media และไม่สร้าง scheduled task

ฐาน GitHub ที่ตรวจ: `9c9ebf7a805240c4f683c3c911efdd596e123d4a`
- `AGENTS.md`: Pure 3D, no screen-space photo overlays, Heitz/PBR, actual rendered acceptance
- `pipeline/_map_scene_webgl2_template.html:955–1030`: FS_SOLID, tD/tV/tSh, tri(), heitzVP(), semantic-ID early return, four triplanar scales
- `movie2scene/_weave_facade_renderer.js`: current Weave part IDs / geometry / native rendering; do not replace
- `.agents/skills/art-director-harness/SKILL.md`: source-bound visual reviews, frame timings and review receipts
- `docs/production/production_harness.contract.json`: observed/measured/designed authority, input hashes, 7 review gates

สิ่งที่ตรวจจาก GitHub **ไม่ยืนยันว่าเหมือน Source ที่ยังไม่ push บน Windows** ต้องเทียบอีกครั้งก่อน integrate

## Design / การเลือกแนวทาง
เลือกโมดูลทดลองแยกจาก renderer ตามข้อเสนอ TB-01/TB-02 ที่ผู้ใช้ให้ทำต่อ ไม่เปิด shader อัตโนมัติ Alternative ที่ไม่เลือก: ย้ายไป THREE.BatchedMesh ทั้งระบบ (ผิด renderer), หรือเปิดทุก material/ทุก scale ทันที (เพิ่ม texture fetches และเสี่ยง regression)

1. `tb_core.mjs`: ตรวจ log เฟรมและสรุป frame interval, CPU submit, optional GPU time, pass draw calls; CPU reference math ของ triangular sampling และ mean-centered variance blend
2. `stochastic_albedo.glsl`: **fragment helper สำหรับ linear RGB albedo ของวัสดุไร้ทิศทางเท่านั้น** ใช้ 3 samples/triangle, deterministic per-vertex offset, textureGrad; ยังไม่เชื่อม FS_SOLID และยังไม่ compile/render บน GPU
3. `tb_plan.json`: flags ทุกตัวปิด, acceptance/backlog TB-01–TB-05
4. `tests/tb_core.test.mjs`: unit / negative tests และ static shader-contract checks; ไม่ใช่ภาพเรนเดอร์
5. `VERIFICATION.json`: ผลที่รันจริง พร้อม SHA-256 ของไฟล์

### ข้อจำกัดของ shader
- เป็น stochastic offset blending + mean/variance compensation แบบประมาณ **ไม่ใช่ full histogram-preserving Heitz implementation**; ไม่มี Gaussianization / inverse histogram LUT
- ใช้ค่าเฉลี่ยของ texture ใน **linear RGB** ที่ถูกต้อง ห้ามหารสี RGB ตรง ๆ ด้วย length(weights) โดยไม่ลบค่าเฉลี่ย
- clamp กลับ [0,1] อาจเปลี่ยน histogram; ต้องวัดภาพจริงก่อนรับรอง ไม่รับประกันไม่มีลายซ้ำทุกมุม
- ไม่มีการหมุน sample ในรุ่นนี้ เพื่อไม่ทำให้ลายไม้/normal orientation เสีย ใช้ดิน/หินก่อน; ไม้, ผนังอิฐ, แผงโซลาร์, normal/roughness maps ยังไม่เปิด
- ไม่แทน `tD`: ช่อง rg/b/a เดิมเป็นข้อมูล slope/height/mottling ไม่ใช่ sRGB albedo
- texture ต้องมี mipmaps และ REPEAT อย่างถูกต้อง; `textureGrad` ใช้อนุพันธ์ UV ก่อน hash/grid discontinuities
- ไม่แก้ geometry, camera pose, collision, character rigs หรือแก้ปัญหา OpenMVS แทนระบบเดิม

## Implementation plan / exact checks
### Task 1 — TB-01 log analyzer
- [x] เขียน negative tests ก่อน: empty/malformed logs, invalid timing, missing device/revision, mismatched pass totals, insufficient samples, GPU disjoint
- [x] ใช้ `node --test experiments/texture_batching/tests/tb_core.test.mjs` เห็น RED เพราะ module ยังไม่มี แล้ว implement `summarizeProfile(frames, metadata, options)`
- [x] CPU GREEN ใน sandbox; ไม่ใช่ GPU/Windows/GitHub Actions
- [ ] เชื่อม collector เข้าจุด draw ของ renderer เดิมโดย flag opt-in: นับทุก main/shadow/ID/bloom/rays pass แยกกัน; เก็บ requestAnimationFrame interval แยกจาก CPU submission time
- [ ] GPU query ต้อง async; ถ้า EXT_disjoint_timer_query_webgl2 ไม่รองรับให้ null/UNAVAILABLE ไม่ใช้ CPU time แทน; ถ้า disjoint ต้อง discard ทุก pending affected queries

### Task 2 — TB-02 isolated stochastic shader
- [x] CPU tests: triangle weights nonnegative/sum=1, negative UV, reconstruct UV, edge continuity, mean-preserving blend, deterministic input, malformed weights
- [x] สร้าง helper + static contract test ว่ามี textureGrad และไม่มี image overlay
- [ ] Compile shader จริงกับ FS_SOLID ในสำเนาฉาก; test feature flag off เท่ากับ baseline; on เฉพาะดิน/หิน
- [ ] Render A/B same geometry/camera/exposure/seed ที่ 360×640, 720×1280 และ profile เป้าหมาย; เช็ก seams, tiling, chromatic variance, moiré, shimmer และ texture fetch cost

### Tasks 3–5 — pending
TB-03 material-aware batching; TB-04 spatial chunks + frustum culling + LOD; TB-05 existing Art Director 8-round loop + independent visual/performance QA. ไม่ได้ implement ทั้งสามใน commit นี้

## รันทดสอบได้ทันทีโดยไม่ใช้ GPU
ใช้ Node.js 20+ (environment ในรอบนี้ระบุใน VERIFICATION.json):

```sh
node --test experiments/texture_batching/tests/tb_core.test.mjs
```

### รูปแบบ profiling input (ตัวอย่างเท่านั้น ไม่ใช่ผลวัด)
```js
import { summarizeProfile } from './tb_core.mjs';
const result = summarizeProfile(realFrameRecords, {
  authority: 'measured',
  scene_sha256: '...64 hex...',
  camera_path_sha256: '...64 hex...',
  runtime: 'Chrome/WebGL2', device: 'actual GPU/device',
  quality_profile: 'preview', resolution: [720, 1280]
}, { warmup_frames: 60, min_frames: 300, target_fps: 60 });
```
แต่ละ record: `{frame_interval_ms, cpu_submit_ms, draw_calls, triangles, pass_calls: {main: n, shadow: n}, gpu_ms: null|number, gpu_disjoint: boolean}`. ใช้ `authority:'synthetic_test'` สำหรับ fixtures; analyzer ไม่เปลี่ยนเป็นหลักฐาน GPU และไม่ปิด 7-Gate QA ให้เอง

## เมื่อเปิดเครื่องกลับมา — ไม่ให้ทับงานเดิม
ถ้าใช้ repo clone ใหม่: fetch branch นี้แล้ว checkout ได้ตาม PR; ถ้า Windows มีงาน uncommitted ให้ดู `git status` และใช้ separate worktree ห้าม reset --hard/pull ทับ source เดิม ส่วน Windows path ที่ไม่ได้เป็น Git repository ไม่ควรถูกแทนด้วย clone โดยตรง

เริ่มกับ Training Lodge ที่มี object plan ใน repo ก่อน (ไม่ต้อง upload คลิป Joni) แยก run directory ใหม่ บันทึก source hashes, geometry IDs, camera path, resolution, exposure, seed และ actual device ใช้ target 60 FPS preview เป็น **เป้าหมาย** ไม่ใช่คำรับรอง; งาน UHD/4K film QA ตรวจแยกจาก preview performance

คง invariants: frame-rate gain ต้องไม่แลก silhouette/lighting/semantic-ID/collider เสีย; frustum culling ไม่ใช่ occlusion culling; shadow caster ต้องตรวจ light frustum แยก; foliage bounds ต้องเผื่อ wind animation; ไม่มี draw-call threshold สากลที่รับประกัน FPS และไม่บังคับ minimum triangles เพื่อผ่าน performance

## Research references (แยกจาก Source ใน repo)
- Heitz & Neyret, HPG 2018: https://eheitzresearch.wordpress.com/722-2/
- Khronos GLSL textureGrad: https://registry.khronos.org/OpenGL-Refpages/es3.0/html/textureGrad.xhtml
- MDN WebGL best practices: https://developer.mozilla.org/en-US/docs/Web/API/WebGL_API/WebGL_best_practices

ยังไม่มี Windows GPU capture, no full repo regression, no integration, no accepted before/after images, no measured FPS improvement และไม่ได้สร้าง `/boost` command ในงานนี้
