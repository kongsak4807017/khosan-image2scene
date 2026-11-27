# Anime Test 01 — Training Lodge / 10-second cloud pilot

คำสั่งเจ้าของวันที่ 28 พฤศจิกายน 2026: ทำคลิปเปรียบเทียบภาพเดิมและ Anime 10 วินาทีโดยไม่ใช้คอมเจ้าของ

## Scope

ใช้ compiled Training Lodge เดิมทั้ง 199 parts และ vertex/index streams เดิม สร้าง `baseline.html` และ `anime.html` จากสำเนา `facade.html` โดยไม่แก้ production template, compiler, main หรือ Draft PR #1

240 frames @24fps, 720×1280, silent. กล้องหนึ่งช็อตเคลื่อนจากมุมกว้างเฉียงผ่านด้านหน้าฉาก ไม่มีตัวละครใหม่ ไม่มีประตู animate ไม่มีเสียง และไม่ใช้ image/video generation หรือ photo overlay

Anime V0 นี้คือ cel lighting + surface-coordinate brush variation + geometry/depth/normal ink. ยังไม่ใช่ full ANM-00–12 renderer: ยังไม่มี general per-part art authoring, full Kuwahara painterly pass, skinned/instanced support, native Oriverse หรือ quality parity กับต้นแบบ

## Run

```bash
node --test experiments/anime10/tests/*.test.mjs
python -m unittest discover -s experiments/anime10/tests -p 'test_*.py' -v
python -B -m movie2scene.weave_facade --object-plan movie2scene/examples/training_lodge.object-plan.json --out-dir workspace/anime10/native
python experiments/anime10/prepare.py --scene workspace/anime10/native/facade.html --out workspace/anime10/bundle
python experiments/anime10/capture.py --bundle workspace/anime10/bundle --out workspace/anime10/preflight --width 360 --height 640 --preflight
python experiments/anime10/capture.py --bundle workspace/anime10/bundle --out workspace/anime10/full
```

ใช้ output directories ใหม่เสมอ ต้องมี requirements เดิม, Playwright Chromium, FFmpeg/ffprobe. Runner cloud ติดตั้งแยกจากเครื่องเจ้าของ ไม่ใช้ self-hosted runner

## Implementation

- `clock.mjs`: absolute frame camera + exact RGB24 IDs + strict bindings กับ material names จริง
- `prepare.py`: bounded, exact-anchor instrumentation เฉพาะ HTML สำเนา; fail on anchor drift; source hashes
- `surface.glsl`: 2-tone diffuse, preserved native shadow/sky occlusion; strokes ยึดผิวของ static geometry
- `ink.glsl`: normal/depth silhouettes ที่ไม่ตัดเส้นทุก part seam
- `runtime.js`: same native buffers, three RGBA8 data outputs (normal coverage, object/role, part/material), shared depth; no float ID packing
- `capture.py`: loopback-only browser requests, original/baseline exact raster parity, random-access raster repeat, actual GPU ID readback, geometry/camera/time equality, frame hashes, FFmpeg exit and ffprobe verification

HDR support required; unsupported target fails, not silently downgraded. Software rendering is explicitly identified in receipts, not counted as target GPU FPS proof. The original color pipeline is retained for causal comparison, including its existing output transfer; this experiment does not claim full color-management migration.

## Cloud workflow

`.github/workflows/anime10.yml` runs on this PR, with a 35-minute hard limit, contents:read and seven-day artifacts. No secrets, deployment, paid GPU runner, scheduled task or production merge. `render-control.json` initially sets full rendering false: inspect actual preflight frames before changing it to true. A full run makes `baseline.mp4`, `anime.mp4`, `comparison.jpg`, debug captures and `evidence.json`.

A `workflow_dispatch` button becomes generally discoverable after the workflow is on the default branch; until then this draft is triggered by PR changes. Do not merge merely to obtain a button.

## Accept/reject boundaries

Engineering PASS is not artistic approval. Evidence must identify software/hardware backend and source commit. Human Surface/Motion acceptance and native performance remain pending until reviewed. Geometry/time parity does not guarantee aesthetic equivalence to One Sweep.

Capture does not use MediaRecorder, wall-clock playback, `-shortest`, external references or guessed render durations. 240 decoded frames and exactly 10 seconds are checked before the `.partial.mp4` is promoted to the delivered name.

## Creative direction

Hook: ภาพนิ่งดูดีแล้ว…แต่พอกล้องเคลื่อน ยังเป็นอนิเมะอยู่ไหม?
Headline: ฉากเดิม เมื่อกล้องเริ่มเคลื่อน
Caption: ทดสอบ Training Lodge และ Anime Profile รุ่นทดลอง — ยังไม่ใช่งานเผยแพร่ฉบับสมบูรณ์
Storyboard: 0–2s wide/establish → 2–7s lateral arc/parallax → 7–10s approach/settle, continuous camera
Art prompt: โลก 3D ต่อเนื่อง มวลเงาชัด ผิวไม้วาดมือ เส้นเลือกเฉพาะขอบสำคัญ ไม่มีผิวพลาสติกหรือ blur กลบรูปทรง
CTA ตรวจรับ: ผิวติดกับบ้านหรือไหลตามจอ และเส้นขอบนิ่งพอหรือไม่?
