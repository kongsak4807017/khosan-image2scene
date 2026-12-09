# จากแบบสถาปัตยกรรมสู่ภาพอ้างอิงและฉาก Weave

ใช้ลำดับนี้กับสถานที่ที่ออกแบบขึ้นใหม่และยังไม่มีภาพต้นทาง ฝ่ายแบบกำหนดพื้นที่ก่อน ฝ่ายศิลป์สร้างภาพอ้างอิงจากมุมจริงของแบบ จากนั้นก่อสร้าง จัดแสง และตรวจภาพที่เรนเดอร์ได้จาก Weave context รุ่นเดียวกัน

## หลักฐานที่ฝ่ายถัดไปใช้

| ฝ่าย | งานและหลักฐาน |
|---|---|
| ผู้กำกับและฝ่ายแบบ | กำหนด beat, set, ระดับพื้น, ผังและรูปด้าน, ช่องเปิด, ทางเดิน, ตำแหน่งพร็อพ, จุดรับแรง และกล้องตั้งต้น เก็บ `DesignPlan` พร้อม hash กับ blueprint ใน cm/Z-up |
| Previs | จับ clay view จากรูปทรงจริงที่เลนส์และเฟรมของช็อต เก็บ `structure_*.png` และ `architecture.json` ตรวจระยะผ่าน จุดบัง และเส้นกล้องจากแบบก่อนเพิ่มงานศิลป์ |
| ฝ่ายภาพอ้างอิง | ระบุผิว โทน แหล่งแสง ความชื้น เวลา และบรรยากาศไว้ใน prompt ต่อช็อต ส่งภาพโครงสร้างเป็น input ของเครื่องมือสร้างภาพ เก็บ prompt จริง ภาพต้นฉบับ และอัตราขยาย UHD ที่ตรวจสอบได้ |
| ฝ่ายพร็อพและฉาก | ยึด blueprint กับ `object_id` สำหรับตำแหน่ง มิติ รูปทรง และจุดสัมผัส จับคู่ recipe, part, material และ collider ภาพที่สร้างใหม่มี `appearance_only` เป็นอำนาจกำหนด ใช้ทิศแสงและพฤติกรรมผิวจากภาพเพื่อจูนวัสดุ |
| ฝ่ายแสงและ FX | แยกสีวัสดุจาก exposure ใช้พิกัดโลกสำหรับแสง ฝน หมอก ควัน ฝุ่น และเงาสะท้อน จับเวลาและจุดกระทบจาก timeline เดียวกับกล้องและเสียง |
| ฝ่ายตรวจภาพ | จับจริงจากกล้องเดิมในแต่ละ revision เทียบสีรายบริเวณและภาพรวม จับ orbit, object-ID และ time-strip สำหรับทรงกับฟิสิกส์ ปักข้อแก้ที่ shot/part และตรวจซ้ำหลัง build |
| ฝ่ายตัดต่อ | อ้าง hash ของผลตรวจหลายมุมและ look review ก่อนล็อกภาพ เก็บเฟรม เสียง และผลตรวจมาสเตอร์ที่ renderer เป้าหมาย |

ภาพจาก generator อาจเพี้ยนตำแหน่งวงกบ พร็อพ หรือสันหลังคา ให้ลงบันทึกแยกจากส่วนของผิวและโทนที่เลือกใช้ เมื่อแบบหรือกล้องจะเปลี่ยน ให้จับ clay และสร้าง look pack ใหม่ตามรุ่นนั้น ภาพอ้างอิงอยู่ในหลักฐานของกองถ่าย การเรนเดอร์ฉากใช้เรขาคณิตกับวัสดุ Procedural จาก Weave context

## รันบนเครื่องใหม่

เริ่มจาก [Rain Porch](../../projects/pilots/rain_porch/project.weave.json) หรือสำเนาโครงการใหม่ที่มีไฟล์ source ตามที่ระบุใน context ติดตั้ง Python, Browser และ dependencies ตาม [README](../../README.md)

~~~powershell
$src = 'projects/pilots/rain_porch/project.weave.json'
$look = 'workspace/reference_study/rain_porch'
$draft = 'workspace/reference_study/rain_porch_authored'
$out = 'workspace/reference_study/rain_porch_build'
python -B -m production prepare-reference $src $look --browser-channel chrome
~~~

แก้ `prompt_S010.txt` และ `prompt_S020.txt` ให้ตรงโจทย์ แล้วส่งแต่ละ prompt พร้อม `structure_S010.png` / `structure_S020.png` เข้าเครื่องมือสร้างภาพ เก็บไฟล์ต้นฉบับเป็น `reference_S010_original.png` และ `reference_S020_original.png` ให้ตรง ID จดขนาด native จากภาพที่ได้จริง คำสั่ง `record-look` เตรียมสำเนา 3840×2160 พร้อมขนาดต้นฉบับและวิธี resampling ใน receipt

เก็บ `regions.json` ที่อ่านด้วยรูปแบบด้านล่าง ค่าเรียงเป็นพิกัดสัดส่วนของกรอบภาพ `[x0,y0,x1,y1]` ตั้งแต่ 0 ถึง 1 เลือกผิวที่มองเห็นจริงในช็อตและพยายามหลีกเลี่ยงขอบวัตถุหรือบริเวณถูกบัง

~~~json
{
  "S010": {"roof": [0.49, 0.342, 0.66, 0.369]},
  "S020": {"wood": [0.245, 0.637, 0.3, 0.72]}
}
~~~

~~~powershell
python -B -m production record-look $look "$look/regions.json" --generator ImageGen
python -B -m production bind-reference $src $look $draft
python -B -m production build "$draft/project.weave.json" $out
python -B -m production compare-look $out --browser-channel chrome
python -B -m production review $out --browser-channel chrome
~~~

ให้ฝ่ายแสงแก้ `lighting`, `materials`, `weather` และ `look_fx` ใน context รุ่นใหม่ แล้ว build และเปรียบเทียบอีกครั้ง `look_qa/look_review.json` เก็บ Lab และ ΔE76 รายบริเวณ รวมถึง LOI/SWD/coherence แบบดัดแปลงสำหรับตรวจโทน เมื่อองค์ประกอบของภาพสร้างกับเรนเดอร์เหลื่อม ให้ดูภาพและตำแหน่งก่อนตีความตัวเลข ใช้ `qa/review.json`, ID pass, orbit และ collider traces ตัดสินทรงและปฏิสัมพันธ์ตามแบบ

ระหว่างที่ยังเก็บงานภาพ ใช้ `python -B -m production master $out --review-cut` เพื่อส่งวิดีโอตรวจ UHD ลงโฟลเดอร์ `review_cut` แล้วตรวจสื่อด้วย `python -B -m production verify-master $out --review-cut` เมื่อรับงานภาพแล้วให้ใช้ `lock-picture` โดยระบุ `look_review_sha256` ควบคู่กับ `review_sha256` และบันทึกการตัดสินของผู้ตรวจตาม [ขั้นตอนมาสเตอร์](EXECUTABLE_PILOTS_TH.md#ล็อกภาพและส่งมาสเตอร์) เก็บไฟล์ context, source receipts, prompt, ภาพโครงสร้าง, ภาพอ้างอิงต้นฉบับ และภาพตรวจไว้กับโปรเจกต์ เครื่องใหม่ใช้แหล่งไฟล์ที่ตรง SHA เดิมเพื่อ rebuild สื่อขนาดใหญ่ส่งผ่านที่เก็บสื่อของโครงการ

เมื่อภาพเดิมขาดผิวหรือมุมสำคัญ ให้เปิดรายการ Image Assist ตามช็อตและตรวจสีผ่าน part-ID pass ตาม [ขั้นตอน Image Assist และคู่มือโลก](IMAGE_ASSIST_WORLD_TH.md)

## เลือกงานวิจัยตามปัญหาที่ต้องพิสูจน์

| งานและสถานะ | วิธีที่ใช้หรือเงื่อนไขก่อนเปิดใช้ |
|---|---|
| รูปทรงและมิติ · ใช้ใน Rain Porch | ใช้แนวทาง 5-Layer Parametric Asset Anatomy กับ recipe, ชิ้นส่วน, material slots, sockets และ collision ตรวจการรองรับของชามและการกระทบน้ำ โครงการนี้มีพฤติกรรมที่ bake ตามช็อต โจทย์วางซ้อนอิสระที่เปลี่ยนรูปหรือชนกันหลายชิ้นต้องพิสูจน์ solver แยก |
| Shader และแสง · ใช้ใน Rain Porch | ใช้แนวทางจาก `abyssal-garden` ได้แก่ Heitz-style variance preservation บนผิว Procedural, ชั้นผิวตามสเกล, shadow map และ sky occlusion เพิ่ม practical, แสงฟ้าแปรตามเวลา และ planar reflection บนอ่างน้ำ เปรียบเทียบผลจากหลายมุม [HPG 2018](https://eheitzresearch.wordpress.com/722-2/) |
| โทนและ Critic · ใช้ใน Rain Porch | ใช้ Lab ΔE76 กับการวัด regional zero-padded multi-scale LOI, sliced Wasserstein บน RGB และ structural coherence เพื่อชี้ตำแหน่งที่ควรตรวจ การประมวลผลของกองถ่ายใช้การดัดแปลงสำหรับประเมินภาพบน rasterizer เดิม [CVPR 2025 LOI](https://openaccess.thecvf.com/content/CVPR2025/papers/Mehta_Locally_Orderless_Images_for_Optimization_in_Differentiable_Rendering_CVPR_2025_paper.pdf) · [CVPR 2021 SWD](https://openaccess.thecvf.com/content/CVPR2021/html/Heitz_A_Sliced_Wasserstein_Loss_for_Neural_Texture_Synthesis_CVPR_2021_paper.html) |
| PBR และ Object RAG · ใช้ใน Rain Porch | Catalog แบบพกพามี 22 วัสดุและ 8 grammar entries ใช้ category และ UID กำกับ material priors เช่นไม้และฐานหิน ตัวสร้างหลักเชื่อม object/part/recipe/shot จาก context ต้องเพิ่มสูตรเฉพาะชิ้นที่ยังไม่มีและตัวอย่างที่ตรวจผ่านก่อนขยายไปสถานที่คนละชนิด |
| สำรวจจากวิดีโอ · พร้อมเส้นทางในระบบ | ใช้ Gaussian Bridge และ COLMAP เมื่อมีเฟรมหลายมุมและจุดวัดสเกล ใช้ OpenMVS เพื่อเพิ่มหลักฐานผิวเมื่อมี backend จริง ส่วน semantic tracks จากคลิปใช้ `production identify` เชื่อมกับแบบเมื่อ landmark และประเภทสอดคล้อง [Video Evidence](VIDEO_EVIDENCE_TH.md) |
| จูนพารามิเตอร์อัตโนมัติ · มีเครื่องมือต้นแบบใน repo หลัก | `camera_calibrator.py`, `per_object_optimizer.py` และ FLIP ตาม backend ที่มี ใช้กับภาพที่จัดตำแหน่งกล้อง/มาสก์ได้ สำหรับภาพสร้างที่รูปทรงเลื่อน ให้จำกัดตัวแปรเป็นวัสดุหรือแสงและทวนผลบนมุมที่กันไว้ [NVIDIA FLIP](https://research.nvidia.com/labs/rtr/publication/andersson2020flip/) |
| งานวิจัยขั้นถัดไป · ยังไม่มีผลยืนยันบนฉากนี้ | SGE และ optimizer จากรายงาน 10 รอบ ต้องมี baseline และวัดการแก้ค่าจริงจาก render loss บน WebGL2 ส่วน temporal sampling, path tracing และการกระเจิงแสงกับสสารให้ประเมินคุณภาพข้ามเฟรมและต้นทุนก่อนใช้ผลิต [Stochastic Gradient Estimation](https://arxiv.org/abs/2404.09758) |

RAG ปัจจุบันเพียงพอสำหรับเริ่มสถานที่ลักษณะ Rain Porch โดยมีฝ่ายแบบตรวจหลักฐาน เพิ่ม coverage ตาม object/part/material และสิ่งแวดล้อมของโปรเจกต์ถัดไป เก็บสูตรที่ผ่านแล้วกับ scale, lighting regime, ตัวอย่างภาพจริง, เวอร์ชันเครื่องมือ และขอบเขตที่ตรวจ เพื่อให้ Agent ดึงชุดวิธีที่ตรงโจทย์และตรวจซ้ำได้
