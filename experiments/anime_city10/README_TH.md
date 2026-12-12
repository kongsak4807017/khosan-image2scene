# CITY10 — Corrective Image2Scene renderer experiment

## Correction

The GIF previously delivered in chat came from the image-generation tool, not Image2Scene. It has no Image2Scene scene code or renderer provenance. It does not fulfill the requested code-rendered ten-second test. Converting that GIF to MP4 would not fix the problem. It is not used here.

## Actual code path

`build.py` imports **pipeline.map_scene_builder.emit_standalone_webgl2_html**, which reads the existing **pipeline/_map_scene_webgl2_template.html**. `city.js` executes in that module's scope and constructs genuine three-dimensional mesh buffers with its **ProcMeshBuilder** (bevelBox, addQuad/addTri, tube, meshLathe). The existing **uploadSolidGeometry**, **renderFrame**, shadow map, sky and final output pipeline draw the frames. No Three.js replacement, image overlay, generated sprite or source-video pixels are loaded.

The code guards the exact engine template Git blob, uses unique-anchor patches on the emitted HTML, and stores hashes in build_receipt.json. It does not rewrite production engine files. This is an **additive experiment, not a merge of the entire Anime Profile V1**.

## Scope / honest limits

Original authored mechanical sculpture and city; sunset palette, utility wires and camera parallax based on the reviewed source properties. Three shots: 0–3s wide, 3–7s wire pass, 7–10s armor detail. 240 frames at 24fps, 720×1280 portrait, no audio. The reference and generated GIF are not required by the runner and are not uploaded to GitHub.

The look is **cel_only_v0**: a profile-specific branch inside the actual solid shader plus existing grading. Full MRT role masks, painterly filtering and dedicated ink passes from the published V1 plan are **not implemented here**. The mechanical figure is static; this tests camera/rendering, not character acting, combat or rig/contact. Existing volumetric occlusion uses building proxies and is not a solved tall-mecha volume. Native Oriverse is not tested. Software WebGL is not a hardware GPU performance benchmark. Visual approval remains false until the output has actually been reviewed.

## Run from a complete repository checkout

```bash
python -B -m unittest discover -s experiments/anime_city10/tests -v
node --test experiments/anime_city10/tests/clock.test.mjs
python -m pip install -r requirements.txt
python -m playwright install chromium
python experiments/anime_city10/build.py --output workspace/city10
python experiments/anime_city10/render.py --directory workspace/city10 --width 720 --height 1280
```

Choose a new output directory for each build. FFmpeg/ffprobe must be on PATH. The matching GitHub Actions workflow uses a hosted Ubuntu runner, read-only repository permission, a 20-minute cap and seven-day artifacts; no local computer, paid GPU service or schedule is created.

## Tests / provenance

CPU tests cover unique patch anchors, source type, shots, palette IDs, frame bounds, absolute seek and output-validation rejection cases. Integration checks on the runner compile the emitted JS/GLSL, compare frame17 → frame239 → frame17 pixels, verify the cel switch changes pixels while vertex/index hashes stay fixed, capture 240 frames, fail on browser/GL errors, and verify H264/24fps/10s with ffprobe.

Artifact: MP4, generated HTML, build receipt, source code, actual PBR/cel comparison captures, selected frames and frame-hash manifest. A green workflow proves these implemented checks, not artwork equivalence or full V1 completion.

## Art brief carried forward, not another image-generation request

Title: เมืองใต้เงายักษ์. Hook: ถ้าเงาที่ทับเมือง ไม่ใช่เมฆล่ะ?
Caption for internal review: ฉากทดลองจากโค้ด Image2Scene เพื่อทดสอบสเกล แสงเงา และการเคลื่อนกล้อง ยังไม่ใช่มาสเตอร์เผยแพร่
Visual direction: original angular mechanical forms, warm sky, purple armor and lime accents, genuine foreground wires and depth. No source-frame overlay.
Review CTA: เมื่อกล้องเคลื่อน รูปทรงและรายละเอียดของฉากยังอ่านเป็นโลกเดียวกันหรือไม่?

## Status

Local CPU validation is recorded separately from GitHub execution. No claim of a rendered video should be made before the render_receipt and Action run exist. No production files or existing PRs are merged by this experiment.
