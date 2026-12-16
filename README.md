# KHOSAN Image2Scene — Agent Kit A/B

**เริ่มอ่านที่ [START_HERE.md](START_HERE.md)** · [กฎกลางสำหรับ AI](AGENTS.md) · [ข้อขัดแย้งที่แก้แล้ว](docs/agentkit/CONFLICT_RESOLUTIONS.md) · [Assets](docs/agentkit/ASSETS.md)

สร้างฉาก procedural 3D ด้วย **KHOSAN Weave Context / native WebGL2** ไม่ต้องใช้ Oriverse editor/MCP, API key, Blender หรือภาพส่วนตัวเพื่อทดลองชุดเริ่มต้น

## เลือกงานให้ถูก

| งาน | ทางเริ่ม |
|---|---|
| AI ใหม่ / เครื่องใหม่ | `START_HERE.md` → doctor → demo → verify |
| รับช่วง Joni R11 | `python -m khosan assets --pack joni-r11-owner` แล้วอ่าน [R11 checkpoint](qa_runs/CPP_WEAVE_CONTEXT_R11_NEXT_RUN.md) |
| หาโมดูลที่มีอยู่แล้ว | `python -m khosan knowledge --route curved-wood` หรือ `fibre-shadows` |
| สำรวจความรู้ที่สะสม | `python -m khosan knowledge` — ดัชนีไฟล์และคำสั่งเก่าที่ควรตรวจ ไม่ลบความรู้ |
| สร้างฉากใหม่ / ประเมินข้าม AI | งาน C/D ยังแยกต่างหาก ไม่อ้างว่า A/B รับรองคุณภาพงานใหม่เท่ากัน |

## รุ่นที่ต้องใช้

งาน A/B อยู่บน review branch **`feature/agent-kit-ab-20261216`** ต่อจาก R11 commit `cdfdad45188a2695d7f2967c944cb66033f9d819` ไม่ใช่การอนุมัติ production และไม่เปลี่ยน default branch โดยอัตโนมัติ ก่อนส่งให้ AI ให้ระบุ commit ของ branch นี้ด้วย (`git rev-parse HEAD`) อย่าอาศัยชื่อรุ่นในบทสนทนาอย่างเดียว

```bash
git clone --branch feature/agent-kit-ab-20261216 --single-branch https://github.com/kongsak4807017/khosan-image2scene.git
cd khosan-image2scene
python -m khosan --help
```

คำสั่ง `doctor`, `knowledge`, `docs-check`, `assets` ใช้ Python standard library เพื่อให้เริ่มตรวจได้ก่อนติดตั้ง renderer ส่วน demo/verify ต้องติดตั้ง dependencies ตาม START_HERE

## ชุดเริ่มต้นที่มีจริง

`training_lodge.object-plan.json` เป็นฉาก authored ไม่มี reference photographs ใช้ native facade + R10 topology UV + R11 surface/endgrain/fibre shader modules เดิม สร้าง texture และรากหญ้าด้วย **Python reference backend** ไม่แอบอ้างว่าเป็น C++20 หรือฉาก Joni ที่ผ่านตรวจแล้ว

```bash
python -B -m khosan docs-check
python -B -m khosan doctor
python -B -m khosan demo --run workspace/runs/my-first-training
python -B -m khosan verify --run workspace/runs/my-first-training
```

เปิด `workspace/runs/my-first-training/facade.html` หรือดู PNG/รายงานใน `qa/` หลังตรวจผ่าน ชื่อ run ต้องใหม่เสมอ ไฟล์เดิมจะไม่ถูกเขียนทับ การ verify ใช้ software WebGL smoke ไม่ใช่ hardware FPS benchmark หรือการตรวจศิลป์ขั้นสุดท้าย

## ความรู้เดิมยังอยู่

เก็บ `docs/production/`, `.agents/skills/`, `rag_library/`, `research/`, tests และหลักฐาน R8–R11 ไว้ ไม่ลบเพื่อปิดบังความขัดแย้ง คำสั่งยุคเก่าเป็น reference เท่านั้นจนกว่าจะเลือก workflow ที่ตรงงาน ดู [knowledge routes](knowledge/routes.json) และ [archive pointers](docs/archive/README-pre-agentkit.md)

README/AGENTS ก่อนปรับคงอยู่ครบใน immutable Git commit และมี archive pointer พร้อม blob ID; ไม่ทำสำเนาเนื้อหาใหญ่หลายชุดมาปล่อยให้ขัดกันอีก

## ขอบเขตความเชื่อถือ

การติดตั้งครั้งแรกใช้เครือข่ายสำหรับ packages/browser หลังจากนั้น demo และ verify ไม่เรียก AI provider และ browser smoke บล็อก external requests ทุกครั้งที่รายงานผลต้องแยก **build**, **ภาพจริง**, **hardware**, **ศิลป์**, **สิทธิ์**, **production approval** ออกจากกัน การที่ source tests ผ่านไม่แทนการเปิดดูภาพ

แผน A/B: [implementation](docs/plans/20261216-agent-kit-ab.md) · รับช่วง: [HANDOFF](docs/agentkit/HANDOFF.md)
