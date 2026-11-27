# 06 — Art Direction, Pilot และ Content Package

## 1. ประเด็นหลัก

เป้าหมายไม่ใช่เพิ่มฟิลเตอร์การ์ตูน แต่สร้างโลกที่ตัวละคร พร็อพ สถาปัตยกรรม พื้นผิว แสง และจังหวะภาพใช้ภาษาเดียวกัน เริ่มจาก location เดิมที่ตรวจได้ แล้วค่อยขยายไป EP54–70 หลัง audit scene/rig readiness ของตอนนั้น

Pilot แรกใช้ Training Lodge จากตัวอย่าง repository; Joni Village เป็น candidate ภายหลังเมื่อได้ snapshot และ baseline จริง ไม่ใช้ชื่อฉากเป็นหลักฐานว่ามี asset พร้อมแล้ว

## 2. Shape Bible ที่ต้องผลิตก่อน shader approval

ทำ sheet ของหลังคา/เสา/ช่องเปิด/บันได/พืช/hero prop ระบุ primary silhouette, secondary forms, bevel/thickness, scale, pivot, anchor/support และ camera distance ที่ต้องเห็นรายละเอียด

Roof ต้องมีมวลและชายคาจริง; columns อ่านสัดส่วนและจุดรับน้ำหนัก; foliage อ่านเป็นกลุ่มใบและช่องว่าง; stairs มีระดับขึ้นถึงชานจริง ไม่ใช้ perspective กลบความสูงผิด; door ต้องมี leaf/hinge/frame/handle แยกเมื่อจะ animate

เกณฑ์: ปิด texture, fog, bloom และ palette แล้วยังอ่านเอกลักษณ์และ spatial hierarchy ได้ รูปทรงที่ยังเป็นกล่องดิบไม่ผ่านแม้ shader สวย

## 3. Surface hierarchy

Hero zone: หน้า/มือ/ลูกบิด/คำบนป้ายต้องคม มีเส้นเท่าที่จำเป็น

Midground: วัสดุใช้ broad brush, grain ที่ลดตามระยะ และ structural lines เลือกเฉพาะที่อธิบายรูปทรง

Background: ลด microcontrast รวมพืชเป็นมวล ไม่เพิ่ม noise เพื่อให้ดูละเอียด เมฆและหมอกต้องไม่ลบ silhouette ที่ใช้เล่าเรื่อง

Texture bombing ลด pattern repetition ได้ แต่ไม่แก้ composition, anatomy, lighting logic หรือ geometry ทั่วไป ต้องทดสอบเป็น ablation แยก ไม่สมมติว่า TB-01–04 ติดตั้งแล้ว

## 4. Color Script ของ pilot (proposed artistic defaults)

ออกแบบ exterior เป็นกลุ่มเย็นที่ยังมีสีวัสดุจริง; doorway practical เป็นกลุ่มอุ่นเล็ก; hero prop มี contrast สูงสุดเฉพาะเมื่อเล่าเหตุการณ์ หลีกเลี่ยงย้อมทั้งฉากด้วยไฟสีน้ำเงิน

แต่ละ shot ต้องมี color-key image, luminance hierarchy, key/practical direction, intentional dark regions และ forbidden highlight zones เป็นหลักฐานอนุมัติ แปลง palette สู่ scene-linear ตาม renderer spec ไม่เลือก hex ใหม่ทุกช็อตโดยไม่มีเหตุผล

## 5. Pilot: ประตูที่เปิดหลังฝนหยุด

ความยาว 15 วินาที @24fps, 360 frames. Primary composition = 1080×1920. ทำ landscape diagnostic views แยกได้ แต่ไม่อ้างว่า crop เท่ากับ portrait design

| Shot / frames | ภาพ/กล้อง | หน้าที่เรื่อง | ตรวจระบบ |
|---|---|---|---|
| s01 / 0–71 | ประตูแง้มอยู่แล้วใน wide framing มี foreground เสาและแสงลอด | Hook เห็นสิ่งผิดปกติตั้งแต่ต้น | silhouette, palette, first-frame readability |
| s02 / 72–167 | กล้องเลื่อนผ่านเสา/ราวเข้าหาประตู | ผู้ชมเข้าใกล้สิ่งที่สงสัย | parallax, occlusion, stroke anchoring |
| s03 / 168–263 | close-up ขอบประตู ลูกบิด เงาบนพื้น | เพิ่มรายละเอียดที่ทำให้ไม่สบายใจ | hero material, ink, shadow/contact |
| s04 / 264–359 | มุมย้อนเผยห้องว่าง แต่ประตูยังขยับ | Reveal ว่าไม่มีคนอยู่หลังบาน | shared world state, reverse view, continuity |

**ข้อจำกัดของของเดิม:** compiler façade ไม่ได้ยืนยันว่ามี interior, door rig หรือ hinge track ครบ Pilot นี้เป็น design target ต้องเพิ่มสิ่งที่ขาดตาม object plan/recipe หลัง baseline อย่าเปิดประตูไปเจอหลังผนังว่างแล้วเรียก shot สำเร็จ ถ้ายังไม่พร้อม ให้ทำ camera-only engineering test ของ façade แยกและไม่เรียกว่าหนัง pilot ครบ

## 6. Prop motion specification

Door event เริ่ม frame12 และจบการเปิดหลัก frame240 ใน reference fixture เป็นคิวออกแบบ ไม่ใช่ physics measurement ต้องเพิ่ม hinge pivot จาก blueprint, rest transform และ swept clearance กับ frame/near wall ตาม ANM-07

ทำลม/ผ้า/ละอองน้ำเฉพาะเมื่อจำเป็นต่อเรื่อง ไม่มี particles บังขอบลูกบิดหรือพื้นเพื่อซ่อน clipping เสียงฝนที่หยุดและไม้ขยับใช้ audio cues เดิมหรือ asset ที่มีสิทธิ์ ไม่สร้างเสียงร้องใหม่เพราะต้นแบบทำได้

## 7. Hooks / Headlines / Caption / CTA

Hook หลัก: “ประตูเปิดแล้ว…แต่ไม่มีใครอยู่ข้างใน”

Headline หลัก: “ใครเปิดประตูหลังฝนหยุด?”

Headline ทางเลือก: “ฝนหยุด ลมก็นิ่ง…แล้วประตูขยับได้อย่างไร?”

Caption เมื่อคลิปผ่านและเผยแพร่จริง: “ฝนหยุดแล้ว ลมก็นิ่ง แต่ประตูบ้านพักกลับค่อย ๆ เปิดออกเอง — เรื่องสั้นต้นฉบับจาก KHOSAN Time”

CTA: “คุณจะเดินเข้าไป หรือปิดประตูจากข้างนอก?”

นี่เป็นเรื่องแต่งเพื่อทดสอบ production ไม่พาดหัวเป็นเหตุการณ์จริง และไม่กล่าวอ้างคุณภาพ/เครื่องมือที่ยังไม่ผ่านหลักฐาน

## 8. Art prompt สำหรับออกแบบ (ไม่ใช่ runtime command)

> ฉากบ้านพักไม้หลังฝนหยุด ออกแบบเป็นโลก 3D ต่อเนื่องที่รองรับมุมกว้าง มุมใกล้ และมุมย้อน หลังคา เสา ราว บันได และประตูมี silhouette ชัด พื้นผิวไม้ใช้รอยสีวาดมือสัมพันธ์กับแนวไม้ ฉากหลังมีพืชเป็นกลุ่มมวลและลดรายละเอียดตามระยะ เส้นขอบคมเฉพาะจุดสำคัญ แสงอำพันลอดจากประตูที่แง้ม ตัดกับบรรยากาศเย็นภายนอก มีเสาใกล้กล้องสร้างระยะหน้า–กลาง–หลัง กล้องระดับสายตา อารมณ์สงบแต่ผิดปกติ ไม่ใช้ผิวพลาสติก ไม่เบลอทั้งภาพ ไม่ตัดเส้นดำทุกใบไม้ และไม่เปลี่ยนมิติของสถานที่ระหว่างมุมกล้อง

ทุกภาพ concept ที่เลือกต้องถอดเป็น geometry/material/camera requirements ก่อนสร้างฉาก Concept image ไม่เข้า renderer เป็น photo overlay และไม่เป็น visual proof ของ implementation

## 9. Pilot review deliverables

shape sheet; 4 color keys; 6 diagnostic views; 1:1 hero crops; ID/normal/depth/mask captures; time-strip; 15s clip; sound cues; build/receipt linkage; issue list พร้อม frame

ผู้ตรวจต้องตอบได้ว่าอะไรดีขึ้นจาก baseline อะไรยังดู CGI และมีความผิดปกติด้าน motion ที่ภาพนิ่งไม่แสดงหรือไม่ ถ้า form ไม่ผ่านให้กลับ Shape Bible ไม่เพิ่ม bloom

## 10. การขยายหลัง pilot

ฉากที่สองต้องเปลี่ยน architecture/material composition และมี reverse view ใช้ profile/schema/adapter เดิมอย่างน้อยส่วนหลัก หากต้องเขียน renderer ใหม่ทุกฉากแปลว่ายังเป็น film-specific code ไม่ใช่ Scene Profile

Character integration ใช้ตัวละครเดิมที่ผ่าน rig readiness เท่านั้น เพิ่ม test ยืนบนบันได/เดินผ่านประตู/จับลูกบิด โดยแยก environment quality จาก facial/action quality ไม่ลดมาตรฐานเพื่อให้ครบตอน
