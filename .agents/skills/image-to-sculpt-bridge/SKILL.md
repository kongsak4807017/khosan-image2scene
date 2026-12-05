---
name: image-to-sculpt-bridge
description: Use when a single object, bust, figurine, or organic prop needs a fitted 3D shape from reference images in Image2Scene, or when an image-to-sculpt case with build/field.npz or out/sculpt.obj is ready to hand off to WebGL2 or Oriverse Weave.
---

# Image-to-sculpt สำหรับ Image2Scene

ใช้ภาพด้านหน้ากำกับส่วนที่มองเห็น และบันทึกที่มาของมุมอื่นก่อนใช้ปรับทรง นำทรงที่ฟิตแล้วมาสร้าง mesh และตรวจซ้ำใน target ของ Image2Scene เหมาะกับวัตถุเดี่ยวที่มีผิวปิด เช่น รูปปั้นและฟิกเกอร์ ส่วน layout ห้องและฉากทั้งฉากใช้ object plan หรือ Movie2Scene

## เตรียมข้อมูล

- ถ้ามี case อยู่แล้ว ใช้ `build/field.npz` สำหรับ SurfaceNets และแยก `out/sculpt.obj` เป็นทรงอ้างอิงจากขั้น `finish` เก็บ `case.json`, source hash, สเกลที่วัดหรือออกแบบ, มุมภาพอ้างอิง และ `checks/sheet_final.png` ของรอบนั้น ไฟล์ OBJ ขั้น `finish` เป็น Z-up ในหน่วย case
- ถ้าต้องสร้าง case ให้ใช้ `i2s.py new`, `prep`, `views`, `hull`, `fit`, `check` และ `finish` ของ image-to-sculpt มุมที่นำเข้าด้วย `views --import DIR --holdout FILE` รองรับภาพพร้อมไฟล์ mask/normal ที่เตรียมเอง เส้นทางเต็มที่ให้ fal ทำ mask, normal, depth หรือสร้างมุมใช้ `FAL_KEY` และส่งภาพไปที่บริการ ใช้เมื่อขอบเขตงานอนุญาตให้ส่งภาพ เส้นทางออฟไลน์จากภาพหน้าอย่างเดียวมีความลึกที่ประมาณจากเส้นขอบ
- ใช้ภาพจริงที่กันไว้อีกมุมตรวจทรง ถ้ามีแต่ภาพมุมที่ AI สร้าง ให้ระบุส่วนที่เกิดจากการอนุมานแม้จะได้ IoU สูง ใช้แผ่นเทียบ normal, silhouette และ depth ตรวจจุดสำคัญก่อนส่งต่อ

รายละเอียดขั้นต้นทางอยู่ใน [i2s CLI](https://github.com/kongsak4807017/image-to-sculpt/blob/454381c13f2506b12d392e9286a8d32fc9549566/README.md#use) และ [มาตรวัดและภาพกันไว้](https://github.com/kongsak4807017/image-to-sculpt/blob/454381c13f2506b12d392e9286a8d32fc9549566/skills/image-to-sculpt/references/checking.md)

## แปลง SDF เป็น mesh

รันจากราก Image2Scene ด้วย Python ตาม requirements ของโปรเจกต์ ตัวอย่างนี้กำหนดความสูงที่วัดได้ 25 ซม. และใช้ด้านที่หันเข้ากล้องต้นฉบับเป็นด้านหน้าวัตถุ

```powershell
python -B .agents/skills/image-to-sculpt-bridge/scripts/convert_field.py `
  workspace/inputs/sculpt_case/build/field.npz --height-cm 25 `
  --out-dir workspace/runs/sculpt_25cm_r1
```

ผลคือ `sculpt_webgl2.ply` หน่วยเมตร, Y-up, +X forward และ `bottom_center` พร้อม JSON บน stdout ที่ระบุ source SHA-256, สเกล และจำนวนสามเหลี่ยม เก็บผลในโฟลเดอร์ใหม่ต่อการแปลง ตัวแปลงใช้จุดกึ่งกลาง voxel `lo + (i + 0.5) * vox` และเติมระยะบวกเฉพาะนอกกริดสี่เหลี่ยมเพื่อให้ SurfaceNets เดิมอ่านได้ กริดละเอียดมากอาจใช้ RAM สูงเมื่อถูกเติมให้เป็นลูกบาศก์ [สัญญารูปแบบ SDF](https://github.com/kongsak4807017/image-to-sculpt/blob/454381c13f2506b12d392e9286a8d32fc9549566/skills/image-to-sculpt/references/conventions.md#volume-and-meshes)

## นำไปใช้ใน target

ตัวแปลงส่งมอบ PLY สำหรับรับช่วงงานโมเดล ถ้างานต้องการฉากที่เปิดได้ ให้ระบุไฟล์หรือ renderer ปลายทาง แล้วประกอบ vertices และ indices เป็น geometry ของ target ก่อนเก็บภาพตรวจ WebGL2 และ Weave ตรวจคนละรอบตาม runtime ที่ใช้จริง ตัวสร้าง façade ใช้สำหรับสูตรอาคารที่กำหนดไว้

| งาน | วิธีและหลักฐาน |
| --- | --- |
| WebGL2 | อ่าน PLY ผ่าน `pipeline/mesh_dissector.py` เป็น indexed mesh หน่วย m/Y-up แล้วต่อเข้าฉากเป้าหมาย ตรวจด้านหน้าและฐานจาก orbit ใช้พิกัดผิว local (`v_op`) กำหนดโซนวัสดุ และใช้ PBR/เงาของฉาก |
| Weave | แปลงจุด WebGL2 `(x,y,z)` เป็น cm/Z-up ด้วย `(100x,-100z,100y)` ตรวจด้านหน้า +X, ฐาน Z=0 และงบสามเหลี่ยม ตรวจรูปแบบ mesh ที่ editor รองรับจาก `mesh_dsl`/`weave_coding` ก่อนสร้าง `.weave` แล้วเก็บภาพจาก revision ของ editor |
| แบบ parametric | ใช้ `python -m pipeline.neural_to_procedural` เมื่ออยากถอดเดือย ขนาด และ recipe ออกจาก proxy ทางที่สร้างหลาย bevel box อาจทำให้รูปทรงอินทรีย์เปลี่ยน ให้เทียบ mesh ที่ emit จริงกับ SDF และภาพต้นทาง |

ถ้าภาพต้นฉบับเป็นมุมเฉียง ให้ตรวจทิศหน้าเชิงกายภาพและหมุน mesh หรือ placement ให้ถูกก่อน Publish หาก `F` ยังมีค่าไม่บวกติดขอบ ให้ขยายหรือสร้าง field ต้นทางใหม่เพื่อรักษาทรงส่วนที่อยู่นอกกริด

## ตรวจรับ

เก็บภาพหน้า ด้านข้าง หลัง และระหว่างหมุนกล้องจาก target จริง โดยใช้ภาพอ้างอิงในใบตรวจ ใช้ Regional LOI CDF, Regional Sliced Wasserstein และ Structural Coherence ตาม `AGENTS.md` ร่วมกับ silhouette, ระยะขอบ และรายละเอียดเอกลักษณ์ของทรง

บันทึก 7 Gates ของ Image2Scene จากหลักฐานของแต่ละรุ่น กำหนด `Motion` และ `Interaction` เป็น `N/A - Static Scene` เมื่อฉากนิ่ง สำหรับชิ้นที่ rig แล้วให้บันทึก time strip และ collider แยกตามพฤติกรรมจริง สถานะของ PLY ในขั้นแปลงคือผู้สมัครสำหรับตรวจทรง ให้ปิดงานเมื่อมีภาพหลายมุม ค่า runtime และ revision ของ target ที่ตรวจแล้ว

ตรวจตัวแปลงด้วย `python -B .agents/skills/image-to-sculpt-bridge/tests/test_convert_field.py -q` ชุดนี้ตรวจกริดไม่เป็นลูกบาศก์ ผิวปิด ทิศหน้า ฐาน ระยะสเกล และการปฏิเสธวัตถุที่ติดขอบกริด
