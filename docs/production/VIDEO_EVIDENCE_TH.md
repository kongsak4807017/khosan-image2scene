# จากวิดีโอต้นฉบับสู่หลักฐานสำหรับ Weave

ใช้ Gaussian Bridge คัดเฟรมและตรวจความเชื่อมโยงกับ source hash, ค่ากล้อง และ mask ของส่วนเคลื่อนไหว ใช้หลักฐานที่ผ่านเกณฑ์ไปวัดและเขียนแบบ ฉากที่เผยแพร่สร้าง geometry, ผิว, แสง และการเคลื่อนไหวจาก Weave context

## คัดเฟรมและทำ manifest

วางวิดีโอของโครงการไว้ที่ `workspace/inputs/` ตัวอย่างใช้สิทธิ์ `OWNED` สำหรับกรณีเจ้าของงานเป็นเจ้าของวิดีโอ ให้เลือกค่าตามสิทธิ์จริงและเก็บที่มาของคำประกาศสิทธิ์ในโปรเจกต์

~~~powershell
python -B -m movie2scene.gaussian_bridge.r1_cli extract-capture `
  --video workspace/inputs/location.mp4 --out-dir workspace/runs/intake_location `
  --capture-id location --rights-status OWNED --rights-reference owner-declaration
python -B -m movie2scene.gaussian_bridge.r1_cli qualify `
  --manifest workspace/runs/intake_location/source_manifest.json `
  --output workspace/runs/intake_location/qualification.json
python -B -m movie2scene.gaussian_bridge.r1_cli colmap-doctor
~~~

ตรวจว่าเฟรมที่คัดเป็นตำแหน่งเดียวกันระหว่างการตัดช็อต มีมุมที่เห็น landmark ซ้ำ มีการเคลื่อนกล้องที่ให้ parallax และมีพื้นที่ตำแหน่งสำคัญที่มองเห็นพอ ถ้ามีสเกลจริงให้ลงแหล่งที่มาและ uncertainty เป็น cm พร้อม validation pose จุดที่โดนบังเก็บเป็นโจทย์ออกแบบ รอบ reference ที่สร้างเพิ่มใช้ควบคุมงานออกแบบและตรวจ consistency

## ขอบเขต OpenMVS และ Gaussian

- `movie2scene.gaussian_bridge` มีตัวตรวจ PLY และชุดข้อมูล พร้อมคำนวณ covariance/การฉายแบบ Unscented Transform สำหรับการทดลองเชิงตัวเลข `r1_cli` มีขั้นคัดเฟรม ตรวจหลักฐาน วางคำสั่ง COLMAP และตรวจ text model
- `pipeline.openmvs_oracle` เป็นเครื่องมือวิจัยสำหรับ proxy และ backend OpenMVS ผลรับเข้าสำหรับงานสำรวจต้องบันทึก backend ที่ทำงานจริง รายการเฟรม เวอร์ชัน ค่ากล้อง สเกล ระยะตกค้าง และ coverage ตามพื้นที่ที่ใช้วัด
- การตรวจในชุดตั้งต้นครอบคลุม unit tests ของ Gaussian, pose และ provenance งาน dense multi-view, native OpenMVS และการ align สเกลจริงรอ dataset ที่ผ่านเกณฑ์และ binaries ที่ตรวจได้ตามแผนพัฒนา

เมื่อมี poses ที่ผ่านการเทียบ การดึง depth/point/mesh มาเป็นหลักฐานช่วยหาตำแหน่งช่องเปิด ระดับพื้นและผิวรองรับ เก็บผลและ uncertainty ไว้ใน source manifest จากนั้นส่ง blueprint และ object plan ให้นักสร้างใช้สูตร Weave ที่แก้พารามิเตอร์และตรวจ collider ได้ [แผนพัฒนาหลัก](MASTER_ROADMAP_TH.md)
