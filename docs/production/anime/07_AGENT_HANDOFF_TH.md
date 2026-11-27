# 07 — Agent Handoff / Operating Contract

## 1. ภารกิจรับช่วง

พัฒนา Anime Scene Profile ตามชุดนี้บน Image2Scene เดิม ทำงานจาก source จริง แยก specification/reference/GPU/visual states และรักษา realistic path ไม่สร้าง Studio หรือ character ใหม่โดยพลการ

อ่าน root AGENTS.md และคำสั่งของ checkout ปัจจุบันก่อน จากนั้น README_TH → source audit → architecture → renderer → timeline → QA → art pilot → implementation plan

## 2. Scope ของสิ่งที่ส่งในรอบเอกสาร

Added: engineering documents, task plan, contract/schema/fixture/tests/validator, validation receipt และลิงก์จาก README

Not changed: production renderer, source compiler, dependencies, native Weave editor, Character Studio, source media, existing automation หรือ status P1–P6

DevSpace account connection ในรอบนี้คืน error จึงไม่รันบน Windows/GPU ของเจ้าของ Reference tests รันใน isolated Linux environment เท่านั้น ห้ามใช้ข้อเท็จจริงนี้สรุปว่าเครื่องเจ้าของเสียหรือ repo ใช้ไม่ได้

## 3. คำสั่งเริ่มงานสำหรับ AI Agent

```text
รับช่วง KHOSAN Anime Scene Profile V1 ใน repository kongsak4807017/khosan-image2scene

1. อ่าน AGENTS.md และ instructions จาก workspace จริง แล้วอ่าน docs/production/anime/README_TH.md และ Implementation Plan ที่ลิงก์อยู่
2. บันทึก branch, HEAD, git status และ existing writer coordination; ไม่ reset/stash/overwrite งานคนอื่น
3. ตรวจ source anchors กับฐาน 9c9ebf7a805240c4f683c3c911efdd596e123d4a; ถ้า HEAD เปลี่ยนทำ integration delta audit ก่อน patch
4. รัน reference tests/validator และ baseline regression ที่ทำได้ บันทึกจริงทุก failure
5. ทำ ANM-00 ก่อน แล้ว ANM-01/02 โดยไม่แก้ shading จน baseline และ scene bindings ตรวจได้
6. Shader tasks ต้องมี failing test, minimal implementation, targeted tests และ baseline regression
7. สร้างภาพจาก target renderer ดูภาพจริงและ 1:1 crops ก่อนรายงาน Visual verified
8. ห้ามใช้ concept image/photo overlay แทนโลก 3D และห้ามถือว่ามีไฟล์ shader เท่ากับ integrate สำเร็จ
9. ไม่เปลี่ยน P1–P6, TB-01–04 หรือ EP54–70 เป็น complete โดยไม่มี evidence ของโปรเจกต์นั้น
10. ปิดรอบด้วย commit, changed paths, commands+results, evidence, blockers และ next exact task
```

## 4. Ownership ที่แนะนำ

| Owner | ขอบเขตไฟล์ | ห้ามทำข้ามฝ่ายโดยไม่มี integration review |
|---|---|---|
| Contract TD | schema/binding/clock | ไม่แก้ look เพื่อทำ tests ผ่าน |
| Render TD | targets/GLSL/adapter | ไม่เปลี่ยน geometry โดยไม่เพิ่ม revision |
| Art Director | shape/color keys/material policy | ไม่อนุมัติภาพที่ยังไม่เปิดดู |
| Motion TD | camera/rig/contact/FX cues | ไม่แก้ shared time/global random ตามใจ |
| QA | captures/metrics/gate receipts | ไม่ปิด gate ด้วย grep token หรือ synthetic evidence |
| Integration owner | builder/runtime entrypoints/README | merge ทีละ verified task และดู regression รวม |

ทีมขนานใช้คนละ worktree/branch และ file ownership ห้ามหลาย agent เขียน template เดียวกันพร้อมกัน การมีตารางนี้ไม่ได้หมายความว่ามี agents ถูกเปิดทำงานในรอบนี้

## 5. Reporting template

```text
Task:
Base commit / result commit:
Scope / target:
Files changed:
Source inspected:
Tests actually run (command, exit code, pass/fail):
Baseline regressions:
GPU compile / renderer identity:
Images and clips actually inspected:
Seven-gate status:
Evidence paths + SHA-256:
Open failures / unsupported targets:
Next exact task:
```

ถ้าตรวจไม่ได้ใช้ BLOCKED/PENDING_EVIDENCE ตาม contract เดิม ไม่ใช้ “น่าจะผ่าน”, “เสร็จ 95%” หรือ “พร้อมใช้” แทนหลักฐาน

## 6. หยุดและกลับแก้เมื่อใด

Stop on: source/hash mismatch, unmapped role, ID collision, unsupported target, missing evidence, frame gaps, mixed revisions, origin/security issue, failure to dispose resources, broken baseline, art rejection

Missing GPU ไม่จำเป็นต้องหยุดงานเอกสาร/CPU validation แต่ต้องหยุดการรับรองภาพ ไม่สั่ง render ซ้ำทั้งเรื่องเพื่อหนีปัญหา geometry หรือ design ที่ยังไม่ผ่าน

## 7. Git / rollback discipline

งาน runtime ใช้ isolated branch ตาม task; commit ขนาด review ได้; ไม่ force push; หาก main เปลี่ยนให้ inspect/reconcile ไม่ overwrite ทั้งไฟล์จาก snapshot เก่า

ไฟล์แผนนี้อ้าง functions ที่ต้องสร้างชัดเจน แต่ไม่อนุญาตให้เขียน placeholder throws แล้วประกาศ feature complete ทุก public function ที่ถูกเปิดใช้ต้องมี working behavior/tests

เก็บ render/master/cache ใน workspace media ไม่ commit binary ขนาดใหญ่โดยไม่มีนโยบาย repository; commit provenance manifest ที่อ้างหลักฐานจริงอย่างเพียงพอ

## 8. Definition of done ของงานถัดไป

ปิด ANM-00 เมื่อ clone/run/baseline proof บน target มีจริง ปิด ANM-01 เมื่อ role bindings ตรวจทุก part และ reject typo ได้ ปิด ANM-02 เมื่อ raw renderer seek จาก absolute frame ผ่าน random-order test ไม่ใช่แค่ CPU fixture

เป้าหมายถัดไปที่มีความหมายคือ baseline scene ใน anime profile แบบหลายมุมและคลิป 15s ที่ผ่าน art review ไม่ใช่จำนวนไฟล์หรือจำนวน agent ที่เพิ่มเข้าระบบ
