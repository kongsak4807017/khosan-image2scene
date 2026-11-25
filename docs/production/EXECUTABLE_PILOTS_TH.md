# รันฉากนำร่องและตรวจรับมาสเตอร์ 4K

เอกสารนี้ใช้กับ Rain Porch และ Sandstone Archive ซึ่งเป็น location ที่ออกแบบขึ้นในหน่วย cm, Z-up, +X forward, +Y left และ bottom_center กำหนดรูปลักษณ์ใน `look.md` ตำแหน่งและระดับใน `blueprint.svg` และข้อมูลผลิตใน `project.weave.json` ภาพแปลนและแหล่งอ้างอิงใช้ตรวจงาน ฉากสร้างชิ้นส่วน ผิว แสง และการเคลื่อนไหวจากโค้ดกับ Weave context

[แผนหลัก](MASTER_ROADMAP_TH.md) · [บทกำกับ AI Agent](PRODUCTION_AGENT_DIRECTIONS_TH.md)

## สร้างและถ่ายพรีวิว

ติดตั้ง requirements จาก README และเตรียม browser ที่ใช้ WebGL2 ได้ การทำ binary master ต้องมี FFmpeg พร้อม `libx264` และ `zscale` รวมถึง FFprobe ใน PATH

~~~powershell
python -B -m production plan projects/pilots/rain_porch/project.weave.json
python -B -m production build projects/pilots/rain_porch/project.weave.json workspace/runs/rain_porch
python -B -m production review workspace/runs/rain_porch --browser-channel chrome
~~~

เปิด `scene.html` เพื่อดูหลายมุม เล่นช็อตหรือเลื่อนเฟรม เปิด `scene.weave` ใน Oriverse เพื่อดู geometry และแสงตั้งต้นที่ rest pose ผิวน้ำ Procedural อย่าง `Basin.Water` ใช้ระบบน้ำ native ของ Oriverse โดยตัวอ่างและผิวน้ำใช้ anchor เดียวกัน ตัวอ่างรับการชนและผิวน้ำสะท้อนผ่าน SSR และท้องฟ้า

ช็อต การเคลื่อนไหว หยดน้ำ ระลอกจากการกระทบ ฝน และสีมาสเตอร์ใช้ cinematic WebGL2 runtime จาก context ชุดเดียวกัน

- `production_plan.json` เก็บ 17 ชนิดของงาน พร้อม job fingerprint, scope และ dependency
- `build.json` เก็บ hash ของ source, renderer และผล build รวม geometry/collider และ socket รายวัตถุ
- `timeline.json` เก็บสถานะเฟรม คิวเสียง จังหวะชน และข้อมูลสำหรับ seek
- `qa/multi_view.jpg`, `qa/time_strip.jpg` และ ID pass ใช้ตรวจแบบหลายมุมและตามวัตถุในช็อต
- `qa/review.json` เก็บ evidence hashes, จุดสัมผัสที่ทดสอบ, ความต่อเนื่องของ orbit และเวลา GPU ตาม preview profile

รัน `python -B -m production impact <earlier.weave.json> <updated.weave.json>` เปรียบเทียบ revision ของ location เดียวกัน การแก้กล้องหนึ่งช็อตเปลี่ยนงาน downstream ของช็อตนั้น ฉากฐานที่เปลี่ยนอาจกระทบเงาและการบังของทุกกล้อง จึงตรวจ capture ที่อ้าง Scene Master รุ่นนั้นซ้ำ

## ล็อกภาพและส่งมาสเตอร์

ให้ผู้ตรวจเปิดภาพทุกมุมและ time-strip แล้วเขียน `art_observations.json` จากสิ่งที่เห็นจริง โดยมี `review_sha256` จาก SHA-256 ของ `qa/review.json` ชื่อ `reviewer` และข้อสังเกตเป็นข้อความใน `shape`, `surface`, `cut` คำสั่งจะรับเฉพาะ hash ของภาพตรวจรุ่นปัจจุบัน

~~~powershell
python -B -m production lock-picture workspace/runs/rain_porch workspace/runs/rain_porch/qa/art_observations.json
python -B -m production master workspace/runs/rain_porch --browser-channel chrome
python -B -m production verify-master workspace/runs/rain_porch
~~~

เก็บ `master.mp4`, `soundtrack.wav`, `opening_4k.png`, `detail_4k.png`, `frames.json` และ `master.json` ด้วยกัน คิวเสียงสังเคราะห์ใช้เวลาจาก solver และผ่านการตรวจ onset หลังถอด AAC การวัด preview FPS และเวลาสร้างมาสเตอร์บันทึกแยกกัน ใช้ชุดเดียวกันสร้าง Sandstone Archive โดยเปลี่ยน path เป็น `projects/pilots/sandstone_archive/project.weave.json` และโฟลเดอร์รันแยก

## ใช้หลักฐานวิดีโอกับงานใหม่

`production identify` รับ observation ที่ผูก source/เฟรมและ landmark cm กับ Weave datum จับคู่จากประเภทและระยะคลาดเคลื่อน แล้วโยง object, recipe, parts และ shot เมื่อ candidate มีมากกว่าหนึ่งให้ผล `AMBIGUOUS` เพื่อส่งกลับฝ่ายแบบ ตัวอย่าง [observations ของฉากนำร่อง](../../projects/pilots/rain_porch/observations.json)

`production survey` รับ source manifest จาก Gaussian Bridge, โฟลเดอร์ภาพที่ใช้จดทะเบียน, COLMAP text model, ใบวัดสเกล และ path ของผลตรวจ ใช้ `point_ids` สองจุดที่มีใน model, `span_cm`, `uncertainty_cm`, `source_note` และ `measured_by` เมื่อผ่าน frame linkage, parallax, reprojection และสเกล จะได้ scale factor ผูกกับ hash ของหลักฐาน การกำหนดแกนและ datum ให้ลงในแบบก่อนใช้พิกัดประกอบฉาก คำสั่ง `openmvs_oracle --backend openmvs_cpu` ต้องมี binary และผลจาก backend ที่ระบุ [ขั้นตอนรับวิดีโอ](VIDEO_EVIDENCE_TH.md)

## ขอบเขตของฉากนำร่อง

Rain Porch ใช้กริปตาม socket จุดรองรับจาก collider ของโต๊ะ และหยดน้ำตามแรงโน้มถ่วงแบบ fixed-step ผลตรวจรับครอบคลุมเหตุการณ์ที่ระบุและเฟรมที่จับภาพ งานเป็นสไตล์ภาพประกอบ 3D ที่กำหนดเอง Sandstone Archive ใช้สูตรและคำสั่งเดียวกันเพื่อทดสอบการนำระบบไปใช้อีกสถานที่ด้วยวัสดุ เวลา และแผนช็อตต่างกัน
