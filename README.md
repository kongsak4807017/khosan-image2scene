# KHOSAN Image2Scene

ชุดตั้งต้นสำหรับสร้าง location แบบ **Procedural 3D จาก Oriverse Weave** บนเครื่องใหม่ เริ่มจากฉากตัวอย่างที่ระบุมิติไว้ใน object plan แล้ว build เป็น `.weave.json`, `.weave` และ WebGL2 preview ที่ใช้ geometry เดียวกัน

[AI Image Assist คลังวัตถุ และคู่มือโลก](docs/production/IMAGE_ASSIST_WORLD_TH.md) · [จากแปลนสู่ภาพอ้างอิงและฉาก Weave](docs/production/REFERENCE_FIRST_TH.md) · [แผนพัฒนาสู่ 4K Cinematic](docs/production/MASTER_ROADMAP_TH.md) · [คู่มือกองถ่าย](docs/production/PROCEDURAL_PRODUCTION_PLAYBOOK_TH.md) · [บทกำกับ AI Agent](docs/production/PRODUCTION_AGENT_DIRECTIONS_TH.md) · [ลำดับงาน Harness](docs/production/production_harness.contract.json)

## ฉากนำร่องสำหรับงานผลิต

Rain Porch ใช้สองช็อตสำหรับตรวจแสงฝน กริปชาม และระลอกน้ำ Sandstone Archive ใช้โครงสร้างการผลิตเดียวกันในแสงเช้าและวัสดุหิน โปรแกรม `production` ตรวจ context และ dependencies, build, จับภาพ, ล็อกช็อต และตรวจมาสเตอร์ UHD [คำสั่งรันทั้งสองฉาก](docs/production/EXECUTABLE_PILOTS_TH.md)

## เริ่มบนเครื่องใหม่

ใช้ Git, Python 3.12 และ Chrome หรือ Edge ที่เปิด WebGL2 ได้ ผลทดสอบของชุดตั้งต้นใช้ Python 3.12.10 บน Windows และ Chrome คำสั่งด้านล่างรันจาก PowerShell

~~~powershell
git clone --branch production/image-assist-world https://github.com/kongsak4807017/khosan-image2scene.git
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
2. ทำ blueprint และกล้องตั้งต้นด้วย `set_id`, `object_id` และ `shot_id` เมื่อออกแบบสถานที่ใหม่ให้จับ clay view จากแบบ ส่งเข้าเครื่องมือสร้างภาพและผูกหลักฐานด้วย [ขั้นตอนจากแปลนสู่ภาพอ้างอิง](docs/production/REFERENCE_FIRST_TH.md)
3. ทำ object plan จากตำแหน่งและมิติที่มีแหล่งที่มา ถ้ามีวิดีโอจริงให้ลง `source_id`, hash, สิทธิ์ สเกล และเฟรมตาม [ขั้นตอนรับวิดีโอ](docs/production/VIDEO_EVIDENCE_TH.md) วิดีโอและเสียงจริงเก็บใน `workspace/inputs/` หรือพื้นที่เก็บสื่อของโปรเจกต์และให้ manifest ชี้กลับถึงไฟล์
4. ให้แต่ละฝ่ายส่ง build และหลักฐานตามสัญญา Harness ไฟล์ JSON เป็นข้อกำหนดลำดับงานและใบส่งต่อ สถานะอัตโนมัติข้ามทั้งกองเป็นงานในแผนพัฒนา
5. ใช้ภาพจริงจาก target renderer ประกอบการรับงาน โดยเก็บผลคุณภาพ 4K และสมรรถนะ preview แยกตามเครื่องและ profile

## สิ่งที่เก็บใน GitHub

| ส่วน | งานที่ใช้ต่อ |
|---|---|
| `AGENTS.md`, `docs/production/` และ `projects/_template/` | เปิดกอง แบ่งความรับผิดชอบ และประเมินคุณภาพซ้ำได้ |
| `movie2scene/`, `production/` และ `pipeline/` | สร้าง Weave façade และ location, ล็อกแบบกับภาพอ้างอิง, สำรวจวิดีโอและตรวจ multi-view ของงานที่เรนเดอร์จริง |
| `rag_library/` และ `.agents/skills/art-director-harness/` | สูตร PBR, บัตรอ้างอิงวัตถุ, คู่มือภูมิประเทศและอากาศ, Weave schema และบทเรียนจากการตรวจ |
| `tests/`, `movie2scene/tests/` และ object plan ตัวอย่าง | ตรวจ geometry, collider, หน่วย, หลักฐาน, และ regression บนเครื่องใหม่ |
| `requirements.txt`, `requirements-tested-win-py312.txt` และ `.gitignore` | ติดตั้งซ้ำ อ้างรุ่น dependency และจำกัดไฟล์ที่เข้า Git |

เก็บไฟล์ต้นฉบับของแต่ละงาน รวมถึงเสียง มาสเตอร์ แคช ผล MVS และภาพตรวจฉบับเต็มในพื้นที่สื่อของโครงการ แล้ว Commit ซอร์ส พารามิเตอร์ และไฟล์กำกับที่อ้าง hash ของหลักฐานที่จำเป็น
