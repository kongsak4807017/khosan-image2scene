---
name: art-director-harness
description: ตรวจรูปทรง วัสดุ แสง และ revision ของฉาก Pure Procedural 3D จากผลเรนเดอร์หลายมุมและ Weave context
---

# Art Director Harness

1. อ่าน [กฎของ repo](../../../AGENTS.md), [บทเรียนจากงานที่ตรวจแล้ว](references/LEARNED_PATTERNS_LEDGER.json) และ [Weave schema](references/weave_scene_schema.json) ก่อนเริ่มฉากใหม่ บทเรียนจาก workspace ต้นทางมีหลักฐานอ้างอิงอยู่ใน archive ของงานนั้น
2. รักษา `object_id` / `part_id` / `material_id` และจับคู่กล้องกับ reference pose ที่ลงทะเบียน ตรวจทรงและวัสดุจากภาพหลายมุม ใช้ LOI/CDF, Regional SWD และ Structural Coherence ประกอบการพิจารณา
3. รัน `python art_director_harness.py --help` จาก root เพื่อเลือก `--scene`, `--ref-dir`, `--schema`, `--workdir`, `--reference-manifest` และ browser channel ให้ตรงกับ build ปัจจุบัน
4. ให้ผู้ตรวจบันทึกผลจากภาพจริงพร้อม hash ของ audit ใช้ `--review-audit` และ `--visual-review` ตรวจรุ่นหลักฐาน เก็บ time-strip ของคลิป, contact trace ของ collider และ frame timings ตามขอบเขตที่กำหนด
5. ส่งข้อแก้เจาะจง ID, เฟรมหรือมุม, หลักฐาน และวิธีตรวจซ้ำ เมื่อผ่าน Source, Shape, Surface, Motion, Interaction, Performance และ Revision ตามขอบเขต ให้เก็บบทเรียนใหม่ที่ตรวจซ้ำได้
6. สำหรับ Training Lodge ให้ใช้ `python -B -m movie2scene.verify_weave_facade` ตาม README เพื่อทดสอบ static geometry, จุดรองรับ, การแก้รายวัตถุ และภาพ UHD รับผลตามสถานะใน receipt ของฉากตัวอย่าง

[การตรวจและส่งต่อระหว่างฝ่าย](../../../docs/production/PRODUCTION_AGENT_DIRECTIONS_TH.md) · [การ bridge เข้า Oriverse](references/oriverse_weave_bridge.md)
