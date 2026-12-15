# KHOSAN Weave Context R9 — C++20 Materials, Curved UV, Lit Fibres and Low-Compute Agent Harness

**New Dec 15, 2026 source-bound feature:** KHOSAN Movie2Scene **Weave Context only**. No Oriverse Editor/MCP. Real Pure 3D with 66 source-bound material parts, SWEEP/CAGE arc-length UV, 13,121 C++20 grounded fibre instances with sun shadows, deterministic LOD, and an AI-ready single-command workflow. **Technical pilot; owner Art Director 7 Gates and production picture lock pending.**

Quick start from this branch (Python 3.12, Node >=18):

~~~sh
python -m pip install "numpy>=1.26" "Pillow>=10.0" "opencv-python-headless>=4.8" "scipy>=1.11"
python -B -m tools.weave_r9_harness --mode inspect
python -B -m tools.weave_r9_harness --mode verify
python -B -m tools.weave_r9_harness --mode build --run-prefix projects/cpp_weave_style_pilot/R9_REVIEW_001
~~~

Optional real Edge QA: `python -B -m tools.weave_r9_harness --mode native-qa --run-prefix projects/cpp_weave_style_pilot/R9_REVIEW_001`. See [R9 Agent Protocol](docs/production/WEAVE_R9_AGENT_PROTOCOL_TH.md), [source checkpoint](qa_runs/WEAVE_R9_CHECKPOINT_20261215.json), [agent skill](.agents/skills/khosan-weave-material-intelligence/SKILL.md). Three compact licensed style recipes replace the 1.3GB upstream study library.

---

# KHOSAN Image2Scene

[ทักษะรับทรงจาก image-to-sculpt](.agents/skills/image-to-sculpt-bridge/SKILL.md) · [ความสามารถ วิธีใช้ และสถานะ Image2Scene](docs/IMAGE2SCENE_CAPABILITIES_TH.md)

ชุดตั้งต้นสำหรับสร้าง location แบบ **Procedural 3D จาก Oriverse Weave** บนเครื่องใหม่ เริ่มจากฉากตัวอย่างที่ระบุมิติไว้ใน object plan แล้ว build เป็น `.weave.json`, `.weave` และ WebGL2 preview ที่ใช้ geometry เดียวกัน

[แผนพัฒนาสู่ 4K Cinematic](docs/production/MASTER_ROADMAP_TH.md) · [คู่มือกองถ่าย](docs/production/PROCEDURAL_PRODUCTION_PLAYBOOK_TH.md) · [บทกำกับ AI Agent](docs/production/PRODUCTION_AGENT_DIRECTIONS_TH.md) · [ลำดับงาน Harness](docs/production/production_harness.contract.json)

## เริ่มบนเครื่องใหม่

ใช้ Git, Python 3.12 และ Chrome หรือ Edge ที่เปิด WebGL2 ได้ ผลทดสอบของชุดตั้งต้นใช้ Python 3.12.10 บน Windows และ Chrome คำสั่งด้านล่างรันจาก PowerShell

~~~powershell
git clone https://github.com/kongsak4807017/khosan-image2scene.git
Set-Location khosan-image2scene
python -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -r requirements.txt
& $py -B -m unittest discover -s movie2scene/tests -q
& $py -B -m unittest discover -s tests -q
& $py -B -m movie2scene.weave_facade --object-plan movie2scene/examples/training_lodge.object-plan.json --out-dir workspace/runs/training_lodge
& $py -B -m movie2scene.verify_weave_facade workspace/runs/training_lodge --browser-channel chrome
~~~

ใช้ `--browser-channel msedge` กับ Edge ที่ติดตั้งแล้ว บน macOS/Linux ใช้ `.venv/bin/python` จาก shell ของเครื่องและเลือก browser channel ที่มี บันทึกผลทดสอบของเครื่องก่อนเปิดงานจริง วิธีเลือก channel อ้างตาม [เอกสาร Playwright](https://playwright.dev/python/docs/browsers#google-chrome--microsoft-edge)

เปิด `workspace/runs/training_lodge/facade.html` แล้วใช้ปุ่ม 1–6 เพื่อดูหลายมุมหรือ F เพื่อหมุนสำรวจ ผล `qa/verification.json` ระบุ hash, จุดรับน้ำหนัก, จุดที่เปลี่ยนหลังแก้พารามิเตอร์ และเวลาเฟรมจริง `qa/facade_uhd.jpg` คือภาพตัวอย่าง 3840×2160 จาก scene build นี้ การใช้ native Oriverse ให้เปิด `facade.weave` แล้วตรวจ compile, playtest และภาพจริงจาก editor ตาม [คู่มือ Weave bridge](.agents/skills/art-director-harness/references/oriverse_weave_bridge.md)

ลองแก้ `objects.EntryStair.params.steps` จาก 7 เป็น 8 ในสำเนา `facade.weave.json` แล้ว build ไปอีก run directory ด้วย `--weave-source` เปรียบเทียบ `facade_build.json` ของสองรุ่น หลังแก้รูปขั้นและ collision ของบันไดฉากต้องยังขึ้นถึงระดับชานเดิม

## เปิดโปรเจกต์จริง

1. อ่าน `AGENTS.md` และทำสำเนา [แบบฟอร์มเปิดกอง](projects/_template/project_brief.md) ไปที่ `projects/<project_id>/project_brief.md` กำหนดเรื่อง สถานที่ รูปแบบภาพ และฉากนำร่อง
2. ให้ฝ่ายภาพอ้างอิงและเขียนแบบลง `source_id`, hash, สิทธิ์ สเกล และส่วนที่ออกแบบ ตาม [การรับหลักฐานจากวิดีโอ](docs/production/VIDEO_EVIDENCE_TH.md) วิดีโอและเสียงจริงเก็บใน `workspace/inputs/` หรือพื้นที่เก็บสื่อของโปรเจกต์ และใช้ manifest ชี้กลับถึงไฟล์
3. ทำ blueprint, shot plan และ object plan ให้มี `set_id`, `object_id` และ `shot_id` ที่เชื่อมกัน ใช้ `training_lodge.object-plan.json` ดูรูปแบบสำหรับ recipe อาคาร 6 ประเภทที่ compiler ตัวนี้รองรับ
4. ให้แต่ละฝ่ายส่ง build และหลักฐานตามสัญญา Harness ไฟล์ JSON เป็นข้อกำหนดลำดับงานและใบส่งต่อ สถานะอัตโนมัติข้ามทั้งกองเป็นงานในแผนพัฒนา
5. ใช้ภาพจริงจาก target renderer ประกอบการรับงาน โดยเก็บผลคุณภาพ 4K และสมรรถนะ preview แยกตามเครื่องและ profile

## สิ่งที่เก็บใน GitHub

| ส่วน | งานที่ใช้ต่อ |
|---|---|
| `AGENTS.md`, `docs/production/` และ `projects/_template/` | เปิดกอง แบ่งความรับผิดชอบ และประเมินคุณภาพซ้ำได้ |
| `movie2scene/` และ `pipeline/` | สร้าง Weave façade, สำรวจเฟรมต้นทาง, ประเมิน camera/multi-view และสร้างรายงานร่วมกับ Harness |
| `rag_library/` และ `.agents/skills/art-director-harness/` | สูตร PBR, structure grammar, Weave schema และบทเรียนจากการตรวจ |
| `tests/`, `movie2scene/tests/` และ object plan ตัวอย่าง | ตรวจ geometry, collider, หน่วย, หลักฐาน, และ regression บนเครื่องใหม่ |
| `requirements.txt`, `requirements-tested-win-py312.txt` และ `.gitignore` | ติดตั้งซ้ำ อ้างรุ่น dependency และจำกัดไฟล์ที่เข้า Git |

เก็บไฟล์ต้นฉบับของแต่ละงาน รวมถึงเสียง มาสเตอร์ แคช ผล MVS และภาพตรวจฉบับเต็มในพื้นที่สื่อของโครงการ แล้ว Commit ซอร์ส พารามิเตอร์ และไฟล์กำกับที่อ้าง hash ของหลักฐานที่จำเป็น

## Anime Scene Profile V1 — แผนพัฒนาและโค้ดอ้างอิง

[เปิดชุดเอกสารฉบับเต็ม](docs/production/anime/README_TH.md) · [แผนลงมือ ANM-00–ANM-12](docs/superpowers/plans/2026-11-27-anime-scene-profile.md) · [คำสั่งรับช่วงสำหรับ AI Agent](docs/production/anime/07_AGENT_HANDOFF_TH.md) · [ผลตรวจ reference](docs/production/anime/VALIDATION.json)

ชุดวันที่ 27 พฤศจิกายน 2026 ครอบคลุม source audit, architecture, schema/API, raw-WebGL2 render graph, G-buffer/GLSL recipes, deterministic timeline, camera/motion/contact, QA และ pilot storyboard มี CPU reference code พร้อม tests รันได้โดยไม่ติดตั้ง npm dependencies:

~~~bash
node --test docs/production/anime/reference/contract.test.mjs
node docs/production/anime/reference/validate.mjs
~~~

**สถานะ: เอกสาร + tested CPU reference; ยังไม่ได้เปิดใช้ anime renderer ใน production หรือยืนยัน GPU/Native/Visual parity** โหมด realistic และ runtime เดิมไม่ถูกเปลี่ยนจากชุดนี้ เริ่มทำจริงที่ ANM-00 ตามแผน ไม่ถือว่าการมี shader specification เท่ากับ renderer ผ่านตรวจแล้ว