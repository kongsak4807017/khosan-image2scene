# AI Image Assist, คลังวัตถุ และคู่มือโลก

ใช้บทนี้เป็นขั้นตอนของฝ่ายแบบ ฝ่ายภาพอ้างอิง ฝ่ายโมเดล ฝ่ายแสงและ FX และฝ่ายตรวจภาพ เริ่มจากไอเดีย แปลน กล้อง และหลักฐานที่มีในโปรเจกต์ [ขั้นตอนจากแปลนสู่ภาพอ้างอิง](REFERENCE_FIRST_TH.md)

## 1. ตรวจว่าภาพพอสำหรับงานก่อสร้างหรือยัง

ให้ฝ่ายภาพอ้างอิงระบุสิ่งที่ต้องอ่านได้เป็นรายช็อต เช่น ผิวโต๊ะใต้ตะเกียง ชิ้นส่วนด้านหลังเก้าอี้ หรือแนวหมอกในหุบเขา ใช้ `covered` เมื่อมีภาพพอในช็อตนั้น ใช้ `coverage_gap`, `material_detail`, `emphasis` หรือ `environment` เมื่อต้องการภาพเสริม หากต้องการมุมใหม่ ให้ฝ่ายแบบลงกล้องใน context และจับภาพโครงสร้างของมุมนั้นก่อน

~~~json
{
  "schema": "image2scene.image-assist-brief/1",
  "goals": [
    {"id": "WideLook", "shot_id": "S010", "need": "covered",
     "focus": "Approved spatial composition and dusk palette"},
    {"id": "WetTimber", "shot_id": "S020", "need": "material_detail",
     "focus": "Warm cedar grain with a distinct diffuse patch and wet sheen",
     "constraints": "Preserve camera, tabletop silhouette, bowl and lantern layout"}
  ]
}
~~~

~~~powershell
python -B -m production assist-plan $look $brief $assist
~~~

ส่งภาพ `inputs` และ prompt จาก `assist_plan.json` เข้า GPT Image เก็บ PNG ต้นฉบับตรงชื่อ `output_file` ให้ฝ่ายศิลป์ดูตำแหน่ง รูปทรง โทน และรายละเอียดที่ต้องการ ถ้าภาพขยับพร็อพ ให้ระบุบริเวณที่ใช้ได้ในบันทึก ภาพเสริมใช้เป็น `appearance_only` มิติและจุดสัมผัสอิง blueprint กับหลักฐานที่วัดได้

เขียน `decisions.json` ให้มี `reviewer`, `generator`, `plan_sha256` และ `goals` สำหรับรายการที่ต้องสร้าง แต่ละรายการมี `state` เป็น `ACCEPTED`, `REJECTED` หรือ `MISSING` และ `note` จากการดูภาพจริง เก็บรุ่นเดิมกับ hash ของ prompt, inputs และผลสร้าง

~~~powershell
python -B -m production assist-record $look $assist "$assist/decisions.json"
~~~

## 2. ดูดสีและวัดลายจากผิวเดียวกัน

กำหนด probe ที่ระบุ `object_id`, `part_id`, `material_id` และ `shot_id` ให้ตรงกับ manifest ฝ่ายศิลป์ชี้ผิวทั้งสองภาพด้วย `reference_box` กับ `render_box` แยกกัน ภาพเรนเดอร์ใช้ตำแหน่งกล้องที่ลงทะเบียนกับแปลนและจับ beauty รวมถึง part-ID pass แบบ PNG จาก build เดียวกัน ใช้ `fit` ตั้ง tint candidate, `holdout` ทวนผลกับบริเวณอื่น และ `detail` วัดลายหรือแสงสะท้อน

~~~json
{
  "schema": "image2scene.material-probes/1",
  "patches": [
    {"id":"TableDiffuse","shot_id":"S020","frame":96,"object_id":"Table",
     "part_id":"Table.Top","material_id":"TableTop","role":"fit","assist_id":"WetTimber",
     "reference_box":[0.15,0.633,0.22,0.698],"render_box":[0.182,0.647,0.277,0.718],
     "notes":"Upper plank face away from the lantern reflection"}
  ]
}
~~~

เพิ่ม probe แบบ `holdout` ที่เห็นผิวเดียวกันจากบริเวณอื่นก่อนตัดสินผล ชุดวัดเก็บ sRGB, Lab, ช่วงความสว่าง, ΔE76, masked SWD, ความแรงของรายละเอียด และทิศลายในภาพ ค่า sRGB มาจากภาพที่มีแสงและการเกรดสีแล้ว ระบบเสนอการเปลี่ยน albedo แบบจำกัดช่วงเฉพาะวัสดุทึบชนิดไดอิเล็กทริก ให้ฝ่ายแสงทดสอบความหยาบและการสะท้อนจากแสงหรือมุมต่าง ๆ เพิ่มเมื่อจำเป็น การเปรียบเทียบ candidate ตรวจ hash ของแปลน กล้อง ผิวที่วัด geometry แสง อากาศ และเฟรมร่วมกัน

~~~powershell
python -B -m production material-review $build $probes $baseline --assist $assist
python -B -m production material-candidate $context "$baseline/material_review.json" TableDiffuse R05 $candidateContext
python -B -m production build $candidateContext $candidateBuild
python -B -m production material-review $candidateBuild $probes $candidateReview --assist $assist
python -B -m production material-compare "$baseline/material_review.json" "$candidateReview/material_review.json"
~~~

เก็บ baseline เมื่อระบบส่ง `RETAIN_BASELINE` เปิดภาพเทียบและทวนหลายมุมเมื่อได้ `SEND_TO_ART_REVIEW` ปรับลายไม้จาก `look_fx.wood_grain` รายวัสดุ ใช้ `along_cm`, `across_cm`, `direction_deg` ในระบบ Weave XY และ `contrast` เพื่อเก็บลายในพิกัดวัตถุ

## 3. อ่านโมเดลสมจริงเป็นหลักฐานสำหรับสร้างสูตร

เก็บแหล่งที่มา ผู้สร้าง เงื่อนไขสิทธิ์และผู้ตรวจ เลือก GLB หรือ glTF 2.0 ที่ใช้ triangle geometry และมี buffer ในพื้นที่โปรเจกต์ สำหรับ Poly Haven ให้ลงชื่อผู้สร้างและ asset URL ไว้ในบัตร [Poly Haven](https://polyhaven.com/license)

ไฟล์ authority ใช้ `schema = image2scene.asset-reference-authority/1`, `asset_id`, `category`, `tags` และ `rights` ที่มี `source_url`, `license_url`, `license`, `creator`, `reviewed_by`, `usage = procedural_reference` งานที่สร้างเองใช้ `license = OWNED` และ `source_ref` ชี้กลับไปยังโปรเจกต์หรือ manifest ต้นทาง ใส่ `recipe_id` เมื่อมีสูตรตรงหมวด และ `rig_slots` สำหรับ body, garment หรือ accessory

~~~powershell
python -B -m production asset-register $model $authority "$library/PaintedWoodenStool.asset-card.json"
python -B -m production asset-query $library 'painted wood stool' --category furniture
~~~

บัตรเก็บขนาด cm, pivot, กลุ่มเมช, material slots, ช่องแผนที่ที่ประกาศ, รายการ joint และ bind signature ของ skin ให้ฝ่ายโมเดลใช้ source mesh ตรวจความกว้าง ความสูง รูปด้าน โครงรับแรง รอยต่อ และหน้าตัด แล้วก่อรูปใหม่ด้วย bevel, sweep, lathe หรือ SDF ตามชนิด เก็บรูปหลายมุมและผล support/collider ในสูตรที่จะนำกลับมาใช้ ค่าจาก texture factors มีความหมายตาม glTF เมื่อมี map ให้ตรวจ map กับช่องสีของมันในงาน Look Dev [glTF 2.0](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html)

สำหรับ AssetREA ใช้ดัชนี preset เดิมคัด body, เสื้อ, กางเกง และเครื่องประดับตาม slot แล้วบันทึกบัตรรายชิ้น ค้นด้วย `--require-rig`, `--rig-slot` และ `--bind-signature` หลังจับคู่แล้วให้ทดสอบ bind pose, retarget, การตัดกันของผ้า, จุดยึด และการสัมผัสของ collider ในท่าที่ใช้ สิ่งเหล่านี้เป็นเงื่อนไขตรวจของชิ้นประกอบในฉาก

## 4. อ่านคู่มือโลกก่อนเลือกชิ้นส่วนและสภาพอากาศ

ชุดข้อมูล `rag_library/world_bible.json` เริ่มจากป่าบนพื้นที่สูง ที่ลุ่มริมน้ำ และที่ราบสูงแห้ง ให้ Agent เลือกภูมิประเทศ ฤดูและอากาศก่อนกำหนดตำแหน่งบ้าน พืช พื้นชื้น การระบายน้ำ และจังหวะที่ปรากฏในช็อต ค่าของ archetype เป็นแบบตั้งต้นของงานออกแบบ สถานที่จริงต้องผูกกับหลักฐานของพื้นที่นั้น

~~~json
{
  "biome":"MontaneWoodland","terrain":"Slope","season":"Wet","weather_mode":"Storm",
  "temperature_c":20,"listener_cm":[0,0,160],
  "material_guide":{"TableTop":"WeatheredTimber","Water":"SurfaceWater"},
  "flashes":[{"id":"DistantLightning","frame":36,"origin_cm":[-26000,6000,20000],
              "duration_s":0.24,"peak":1.07}]
}
~~~

ใส่ข้อมูลข้างต้นใน `world` ของ Weave context แล้วรัน `python -B -m production world-plan $context $worldPlan` แผนระบุเงื่อนไขภูมิประเทศ, สูตรที่ใช้ได้, กฎของผิว และเวลาเหตุการณ์ เมื่อ build ไฟล์ `world_plan.json` ผูกกับรุ่นฉาก การเรนเดอร์ใช้แสงฟ้าจากฟ้าแลบตามเฟรม แล้วให้ฟ้าร้องตามระยะและอุณหภูมิใน timeline เดียวกัน ฝน ลมและความเปียกอ่านค่าจาก `weather` ของฉาก [หลักการหน่วงเวลาของฟ้าร้อง](https://www.weather.gov/safety/lightning-science-thunder)

วัสดุในคู่มือแยก PBR, IOR, transmission, alpha coverage และบทบาททางกายภาพ ตัว Preview รุ่นนี้มี shading ผิวทึบกับน้ำสะท้อนแบบระนาบและระลอกน้ำ กระจกและผ้าโปร่งมีสัญญาข้อมูลสำหรับพัฒนาสูตรและทดสอบ renderer สายฟ้าผ่าถึงพื้น การไหลของน้ำ และการเปลี่ยนสภาพจากการปะทะใช้แบบจำลองเฉพาะเมื่อเพิ่มในขอบเขตงาน [Khronos Transmission and Volume](https://github.com/KhronosGroup/glTF-Tutorials/blob/main/AddingMaterialExtensions/AddingMaterialExtensions_003_TransmissionAndVolume.md)
