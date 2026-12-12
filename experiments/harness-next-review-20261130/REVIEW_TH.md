# รีวิว 01: ทดสอบผ่าน 75 ข้อ แต่ Harness Next ยังไม่ควรรับงานจริง

**วันที่:** 30 พฤศจิกายน 2026  
**ผู้ตรวจ:** AI assistant ในแชทเดียวกับผู้ร่าง — self-review ไม่ใช่ independent review  
**ต้นฉบับ:** `KHOSAN_Harness_Next_Draft_2026-11-30.zip`, version `0.1.0-draft`  
**คำตัดสิน:** `REQUEST_CHANGES_BEFORE_NATIVE_INTEGRATION`

## บทรีวิว

ส่วนที่ผมชอบของร่างนี้คือ มันเริ่มแยก “โค้ดทำงาน” ออกจาก “ภาพผ่าน” อย่างจริงจัง ผลลัพธ์ของตัวประเมินยังบังคับ `release_allowed: false` และ `visual_quality_verified: false` ทุกครั้ง ไม่เอาจำนวน shader หรือความละเอียดของ geometry มาแทนคุณภาพงานภาพ [S1]

แต่เมื่อทดลองด้วยข้อมูลที่ดูครบถ้วน ผมพบว่าเรายังเชื่อข้อความในบางช่องมากเกินไป ชื่อ retest ที่ไม่ใช่งานจริงยังผ่านได้ คำขอ override สามารถชี้ไปยังวัตถุที่ไม่อยู่ในขอบเขตได้ และค่าจาก probe ยังไม่มีข้อบังคับให้ผูกกับงานเก็บภาพของตัวเอง ผลทดสอบ 75 ข้อจึงยืนยันได้เฉพาะพฤติกรรมที่ tests เดิมครอบคลุม ไม่ได้ยืนยันว่าปิดช่องว่างทุกจุดแล้ว [E1, E2]

**ข้อสรุปของรีวิวคือ เก็บสถาปัตยกรรมนี้ไว้ แต่ต้องปิดช่องว่างการผูกหลักฐานและขอบเขตการแก้ไขก่อนต่อ Native Adapter** ผมยังไม่ได้แก้โมดูลต้นฉบับในรอบนี้ เพื่อให้ตรวจซ้ำได้ว่าประเด็นที่พบเกิดจากโค้ดรุ่นใด ไม่ใช่แก้เงียบ ๆ แล้วรายงานว่าทุกอย่างผ่าน

## ขอบเขตและหลักฐาน

อ่าน source จาก ZIP ที่แนบจริง ไม่ใช้คำตอบก่อนหน้าแทนไฟล์ รัน unit tests ของร่างครบชุดอีกครั้งด้วย Node.js v22.16.0 บน Linux: **75 ผ่าน, 0 ไม่ผ่าน, exit 0** [E1]

จากนั้นเพิ่มกรณีทดสอบแยกโดยใช้สำเนา 7 โมดูลที่เหมือนต้นฉบับทุก byte มี **3 control cases ผ่าน และ 4 safety expectations ไม่ผ่าน, exit 1** [E2] ตัวอย่างมีไว้ตรวจ logic เท่านั้น: PNG 1×1 และข้อมูล `native/measured/reviewer` ใน fixture เป็นข้อมูลสมมติที่ประกาศไว้ ไม่ใช่ภาพเรนเดอร์หรือการวัดบน GPU

ตรวจชื่อปลายทางแล้วเป็น `kongsak4807017/khosan-image2scene`; base commit ขณะตรวจคือ `24056760315c87ee69828550ca5e9d95137caad1` ไม่มีการตรวจ checkout ของ Windows เพราะ DevSpace ตอบ connection error การอ่าน repository ไม่ทดแทนการตรวจเครื่องจริง

**P1** ในรายงานนี้หมายถึงต้องแก้ก่อนใช้ตัวประเมินกับ native integration; **P2** หมายถึงข้อผิดพลาดด้านความทนทานที่ควรแก้ก่อนผูกกับ Agent orchestration ไม่ใช่ระดับความรุนแรงของช่องโหว่ระบบ production ที่เปิดใช้งานอยู่

## HN-R01 — P1: Probe ยังไม่ถูกผูกกับงานเก็บภาพและภาพที่ตรวจ

**ตำแหน่ง:** [source/gates.mjs:50–65](source/gates.mjs#L50-L65)

โค้ดตรวจ `authority`, `frame`, `target_ids` และตัวเลข framing/detail แต่ยังไม่ตรวจ job identity, camera/profile signature หรือ hash ของภาพที่ probe นั้นวัดมา [S2]

**วิธีทำซ้ำ:** ใช้ control fixture เดิม เปลี่ยนเฉพาะ `probe.job_key` ให้ขัดกับ job key ที่คำนวณจาก contract/shot/profile/frame แล้วสร้าง hash ของไฟล์ตาม bytes จริงและผูก review กับ capture ใหม่ ผลยังเป็น `READY_FOR_HOST_REVIEW` [E2: HN-R01]

ต้องอธิบายให้ตรง: `job_key` เป็น field ที่เพิ่มในตัวอย่างเพื่อชี้ช่องว่าง schema; v0.1 ยังไม่ได้ประกาศหรือบังคับ field นี้ นี่จึงเป็น **binding contract ที่ยังขาด** ไม่ใช่การอ้างว่า implementation ของ field ที่มีอยู่เสีย และผลดังกล่าวยังไม่อนุญาต production release

**ผลกระทบที่เป็นไปได้:** ค่าที่วัดจากช็อตหรือกล้องอื่นอาจถูกบรรจุใน capture ใหม่ โดยตัวประเมินยังพิสูจน์ความสัมพันธ์ระหว่างภาพกับ probe ไม่ได้ การมี hash ที่ตรง bytes ช่วยตรวจการเปลี่ยนไฟล์ แต่ไม่ได้พิสูจน์ต้นกำเนิดของค่าการวัด

**แนวแก้ที่เสนอ:** ให้ Host สร้าง probe receipt จาก job ที่ลงทะเบียน โดยเชื่อม `job_key`, `frame_sha256`, camera/profile signature และ source identity แล้วตรวจความตรงกันก่อนประเมินค่าตัวเลข ไม่ให้ Builder เขียนข้อมูลที่อ้าง provenance เองแล้วถือเป็น authoritative

**เกณฑ์ปิดงาน:** probe ที่ไม่มี binding หรือมี binding ผิดต้องถูกปฏิเสธ; control ของงานเดียวกันต้องยังผ่านขั้น metadata; รายงานต้องไม่อ้าง visual/GPU approval

## HN-R02 — P1: Retest อ้างชื่องานที่ไม่มีอยู่ได้

**ตำแหน่ง:** [source/agent-policy.mjs:15](source/agent-policy.mjs#L15)

`retest_jobs` ถูกตรวจเพียงว่าเป็นรายการข้อความไม่ว่างและไม่ซ้ำ ไม่ได้ตรวจว่าชื่อนั้นอยู่ใน capture plan หรือครอบคลุมงานที่เปลี่ยนจริง [S3]

**วิธีทำซ้ำ:** ใน patch ที่ค่าอื่นถูกต้อง เปลี่ยน `retest_jobs` เป็น `['JOB_THAT_DOES_NOT_EXIST']` ผลคือ `{allowed:true,reasons:[]}` [E2: HN-R02]

**ผลกระทบ:** Agent อาจมีแผนทดสอบที่ดูครบในเอกสาร แต่ไม่มีงานที่จะรันได้จริง หรือเลือกทดสอบเฉพาะมุมที่ไม่โดนผลกระทบ ตัวฟังก์ชันนี้เป็น policy decision ไม่ใช่ตัวเขียนไฟล์; รายงานไม่ได้อ้างว่าได้ใช้มันแก้ production แล้ว

**แนวแก้ที่เสนอ:** เพิ่มทะเบียนงานจาก Host และ required affected-job set ที่คำนวณจาก patch scope ตรวจทั้ง job existence และ coverage รวม regression sentinels ห้ามให้ Agent เลือกเฉพาะชื่อที่ทำให้ผ่านเอง

**เกณฑ์ปิดงาน:** ปฏิเสธ job ที่ไม่มีจริง, job คนละ revision/profile และแผนที่ขาด affected shots; อนุญาตแผนที่ตรงและครบ

## HN-R03 — P1: Override target ไม่ถูกตรวจเทียบขอบเขตที่ได้รับอนุญาต

**ตำแหน่ง:** [source/agent-policy.mjs:10–16](source/agent-policy.mjs#L10-L16), [source/contract.mjs:7–9](source/contract.mjs#L7-L9)

ส่วนต้นตรวจ `patch.target_ids` กับ `allowed_targets` แต่ส่วน `overrides` เรียกเพียง `overrideApproved()` ซึ่งตรวจรูปแบบ target/reason/approval fields และช่วงเฟรม ไม่ได้เทียบ target ใน override กับ allowed scope [S3, S4]

**วิธีทำซ้ำ:** context อนุญาตแค่ `house` และ patch.target_ids ยังเป็น `house` แต่ override.target_id เป็น `off-scope-object` พร้อม approval fields แบบ fixture ผลยังเป็น `{allowed:true,reasons:[]}` [E2: HN-R03]

**ผลกระทบ:** ขอบเขตการแก้ที่อ่านจาก target_ids กับสิ่งที่จะเปลี่ยนผ่าน override ไม่จำเป็นต้องเป็นขอบเขตเดียวกัน ยังต้องให้ Host ตรวจสิทธิ์จริง; การกรอกชื่อ `approved_by` ไม่ได้ยืนยันตัวบุคคลหรือสิทธิ์

**แนวแก้ที่เสนอ:** ทุก override target ต้องอยู่ใน authorized scope หรือมี scoped exception ที่ Host ตรวจสอบอย่างอิสระ ผูก exception กับ issue, revision, target, action และช่วงเฟรม ไม่รับ hash สมมติเป็นการอนุมัติ

**เกณฑ์ปิดงาน:** target นอกขอบเขต, approval ผิด revision/ช่วงเฟรม หรือผู้อนุมัติไม่มีสิทธิ์ต้องถูกปฏิเสธ โดยไม่แก้ allowed_targets ให้กว้างขึ้นอัตโนมัติ

## HN-R04 — P2: ข้อมูล list ผิดชนิดทำให้ policy throw แทนคืนผลปฏิเสธ

**ตำแหน่ง:** [source/agent-policy.mjs:14](source/agent-policy.mjs#L14)

แม้ loop ก่อนหน้าจะบันทึกเหตุผลว่าข้อมูล files ไม่ถูกต้อง แต่ยังไปเรียก `p?.files?.some(...)` ต่อ หาก files เป็น string ซึ่งไม่ใช่ null/undefined จะเกิด TypeError [S3]

**วิธีทำซ้ำ:** เปลี่ยนเพียง `files:['scene.mjs']` เป็น `files:'scene.mjs'` ผลคือ `TypeError: p?.files?.some is not a function` [E2: HN-R04]

**ผลกระทบ:** malformed output จาก Agent อาจทำให้ orchestration หยุดด้วย exception แทนคืน `{allowed:false,reasons:[...]}` ไม่ใช่การอนุญาต patch โดยตรง และไม่ควรเรียกว่า fail-open

**แนวแก้ที่เสนอ:** validate shape ของ p/context ก่อนใช้ array methods หรือคืน structured denial ทันทีเมื่อชนิดข้อมูลไม่ถูกต้อง ห้ามแก้ด้วย catch ที่คืน allowed=true

**เกณฑ์ปิดงาน:** string/object/number/null ใน array fields ต้องไม่ throw และต้องได้ผลปฏิเสธพร้อมเหตุผล; valid input ต้องยังทำงาน

## สิ่งที่ทำได้ดี และสิ่งที่ไม่ควรตีความเป็นบั๊กใหม่

ระบบตรวจ hash ของไฟล์, เปรียบเทียบ outer identity และปฏิเสธ review เก่าที่อ้าง capture คนละชุดมีอยู่จริง การทดลอง control C02/C03 ยังให้ผล STALE/BLOCKED ตามคาด [S1, E2]

ข้อจำกัดเรื่อง native adapter ยังไม่เชื่อม, PNG ตรวจเพียง header, ความน่าเชื่อถือของ reviewer และ provenance ของ performance เป็นขอบเขตที่ร่างเปิดเผยอยู่แล้ว ไม่ควรนำมานับเป็น “บั๊กใหม่ที่ค้นพบ” เพื่อเพิ่มจำนวนประเด็น

รีวิวนี้ไม่ได้พิสูจน์ว่าฉากสวยขึ้น ไม่ได้วัด FPS ไม่ได้ตรวจ Animation/IK และไม่ได้สำรวจทุก branch ของ Character Studio หรือ Image2Scene

## แผนแก้ก่อนรอบ Native

ทำ candidate แยกจาก snapshot นี้ เพิ่ม trusted binding contract → retest plan validation → override scope checks → malformed-input denial แล้วรัน tests เดิมและ tests ใหม่ทั้งชุด

เมื่อ tests ผ่านแล้ว ยังต้องต่อ adapter กับ renderer เดิม จับภาพ/คลิปจริง และส่งให้ผู้ตรวจคนละรอบที่มีหลักฐานการตรวจจริง **การผ่าน safety tests ไม่ใช่การผ่าน Visual QA**

กฎที่ Agent ควรนำไปใช้ต่ออยู่ใน [AGENT_REVIEW_RULES_TH.md](AGENT_REVIEW_RULES_TH.md); ยังไม่ได้ติดตั้งเป็น policy ถาวร

## ตัวอย่างสื่อสารรีวิวสำหรับ KHOSAN Time — ยังไม่ใช่คลิปที่ผลิตแล้ว

**ประเด็น:** การทดสอบที่ผ่าน ไม่ได้แปลว่าทดสอบครบ  
**Hook:** “ผ่าน 75 tests แต่ผมยังไม่ให้ระบบนี้รับงานจริง”  
**Headline:** “Tests ผ่าน ทำไมยังไม่พร้อม?”  
**Caption:** “ทดลองตรวจ Harness Next ด้วยข้อมูลผิดชุด พบช่องว่าง 4 จุดที่ต้องแก้ก่อนต่อ renderer จริง รอบนี้เปิดทั้งผลที่ผ่านและผลที่ยังไม่ผ่าน เพื่อให้รอบพัฒนาถัดไปตรวจซ้ำได้”  
**Storyboard:** 0–3 วินาที แสดง 75 tests ที่ผ่าน → 3–8 วินาที สลับ job ของ probe → 8–14 วินาที แสดง retest ที่ไม่มีจริงและ override นอกขอบเขต → 14–20 วินาที ปิดด้วย 4 ประเด็นที่ยังเปิดและสถานะยังไม่ทดสอบ GPU  
**Prompt ภาพเป้าหมาย:** “ภาพปกบทรีวิวซอฟต์แวร์ จัดองค์ประกอบจากบันทึก test จริง ให้ตัวเลข 75 ที่ผ่านเป็นข้อมูลรอง และรายการข้อค้าง 4 จุดเป็นจุดสนใจ แยกสถานะ CPU tests กับ Native GPU ชัดเจน ไม่แสดงฉากเรนเดอร์ที่ยังไม่ได้ผลิต ไม่สร้างภาพหลักฐานปลอม”  
**CTA:** “คุณอยากเห็นหลักฐานส่วนไหนก่อนให้ Agent รับงานจริง?”

## แหล่งตรวจย้อนกลับ

- **S1:** [source/gates.mjs](source/gates.mjs) — unchanged source snapshot
- **S2:** [source/gates.mjs:50–65](source/gates.mjs#L50-L65) — probe validation
- **S3:** [source/agent-policy.mjs](source/agent-policy.mjs) — authorization checks
- **S4:** [source/contract.mjs](source/contract.mjs) — overrideApproved
- **E1:** [verification/source-manifest.json](verification/source-manifest.json), [verification/baseline-tests.tap.gz](verification/baseline-tests.tap.gz) — original archive fingerprint and fresh baseline log
- **E2:** [verification/reproduction.json](verification/reproduction.json), [verification/expected-safety.tap.gz](verification/expected-safety.tap.gz), [review/cases.mjs](review/cases.mjs), [review/expected-safety.test.mjs](review/expected-safety.test.mjs) — executable cases and observed results

รายงานนี้เสนอผล review ไม่ใช่ approval หรือ merge authorization และไม่ได้แก้ source ของ Harness ต้นฉบับ
