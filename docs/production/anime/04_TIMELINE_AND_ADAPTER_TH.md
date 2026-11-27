# 04 — Timeline, Camera, Motion, Adapter และ Capture

## 1. สัญญาที่รันได้ตอนนี้กับสัญญา production

`reference/contract.mjs` เป็น CPU reference ที่ทำ validation, frame evaluation, coordinate conversion, ID packing, stateless RNG, role selection, capability policy และ gate-policy assessment จริง ไม่มี renderer import

`reference/pilot.contract.json` เป็น UNBOUND_DESIGN_FIXTURE เสมอ ไม่ใช่ production manifest ที่ load แล้วสร้างบ้าน/ประตูได้ รูปแบบนี้ตั้งใจป้องกันการยกระดับตัวอย่างเป็นหลักฐาน integration การ bind resource ใช้ runtime sidecar ใหม่ใน ANM-01 ซึ่งต้องชี้ actual part IDs/camera tracks/build hashes

## 2. API ที่ทดสอบแล้วใน reference

```ts
validateContract(value: object): object;
stateAtFrame(contract: object, frame: number): Readonly<{
  frame: number; shot_id: string; camera_id: string;
  world_time_s: number; shot_time_s: number;
  pose_frame: number; pose_time_s: number;
  active_events: readonly string[];
}>;
weaveToGl(v: [number,number,number]): number[];
glToWeave(v: [number,number,number]): number[];
encodeId24(id: number): number[];             // bytes 0..255
 decodeId24(bytes: number[] | Uint8Array): number;
random01(seed: number, objectId: number, sampleIndex: number): number;
resolveStyleRole(contract: object, objectId: string, materialId: string): string;
chooseTarget(renderer: string, caps: object, strict?: boolean): string;
assessGates(gates: object[], revision: string, dynamic: boolean): {
  policy_ready: boolean; artifacts_verified: false; issues: string[];
};
```

Reference validate ทุกครั้งก่อน evaluate เพื่ออ่านง่าย/ป้องกันข้อมูลผิด Production ควร validate หนึ่งครั้งแล้วใช้ immutable compiled contract ไม่วนตรวจ schema ทุก pixel/frame โดยไม่จำเป็น

`active_events` เป็นรายการเหตุการณ์ที่เกิดแล้วตาม absolute frame ไม่ใช่ callback queue จึง seek กลับก่อนเหตุการณ์แล้วรายการว่างได้ ไม่ทำ event side effects ซ้ำ

## 3. Proposed renderer adapter API (ยังไม่ implemented)

```ts
type DebugView = 'beauty' | 'color' | 'normal' | 'depth' |
  'object_id' | 'part_id' | 'material_id' | 'style_role' | 'paint_mask' | 'ink';
type TargetName = 'raw_webgl2' | 'oriverse_native';
interface FrameReceipt {
  frame: number;
  shot_id: string;
  build_sha256: string;
  state_sha256: string;
  renderer_target: TargetName;
  quality_profile: string;
  width: number;
  height: number;
  warnings: string[];
}
interface AnimeAdapter {
  readonly apiVersion: 'khosan.anime-adapter/1';
  ready(): Promise<void>;
  metadata(): Readonly<Record<string, unknown>>;
  seekFrame(frame: number): Promise<FrameReceipt>;
  setDebugView(view: DebugView): void;
  setProfile(profile: 'realistic' | 'anime_painted_v1'): void;
  dispose(): void;
}
```

Expose `window.KHOSAN_ANIME` เฉพาะ build ที่มี adapter จริง ทุก error ต้อง reject ไม่ swallow แล้ว return receipt สำเร็จ browser caller รอ ready/seekFrame resolve ก่อน screenshot ไม่ใช้ sleep 3 วินาทีเป็น readiness contract

`ready` รอ resource/build validation และ program link; `seekFrame` evaluate → reset complete state → apply transforms/camera/lights → update shadow inputs ตาม dependency → draw passes → return receipt เมื่อ frame พร้อม capture

`metadata` ต้องแสดง source/build/profile/shot hash, runtime, dimensions, actual GPU/renderer string เมื่ออ่านได้ และ flags เช่น software renderer ถ้าอ่าน GPU identity ไม่ได้ให้ลง unknown ไม่เดา

## 4. Time model

- Canonical time = integer frame index; interval ของ shot เป็น `[start_frame,end_frame)`
- `world_time_s = frame * fps.den / fps.num`
- last frame ของ 15s@24fps คือ 359; frame_count=360 ไม่ใช่เรนเดอร์ 0..360
- pose hold phase เริ่มใหม่ทุก shot: `poseFrame = shotStart + floor((frame-shotStart)/hold)*hold`
- Camera ใช้ world/shot time ต่อเนื่อง ไม่ใช้ pose time โดยอัตโนมัติ
- Rational FPS เช่น 24000/1001 เก็บ num/den ไม่เก็บ 23.976 ที่ถูกปัดแล้ว
- Cue/visibility state มาจาก absolute event times; ไม่ใช้ `if (t crossed)` เป็น source of truth

Test ต้องรวม cut ที่เฟรมคี่, frame ก่อน/ตรง/หลัง cut, frame=-1, frame=count, fractional/NaN, สุ่ม seek และกลับ frame เดิมหลัง resize

## 5. Pure evaluation ของการเคลื่อนไหว

ตัวอย่าง recipe สำหรับประตู (ยังต้องมี hinge/pivot geometry จริง):

```js
function doorAngleAtFrame(frame, beginFrame, endFrame, openRadians) {
  if (!(endFrame > beginFrame)) throw new RangeError('invalid door cue');
  const u = Math.max(0, Math.min(1,(frame-beginFrame)/(endFrame-beginFrame)));
  return openRadians * u*u*(3-2*u);
}
```

ทุกครั้งที่ seek ให้ตั้ง rotation จาก rest transform + angle ไม่ใช้ `rotation += angle` การหมุนต้องรอบ hinge ใน local space จาก blueprint แล้วแปลงผ่าน bridge เดียวกับ geometry ไม่หมุนรอบ center แล้วแก้ด้วยตำแหน่งสุ่ม

สำหรับ spring/cloth/particles ที่ต้องมี state: ใช้ analytical closed form หรือ fixed-step simulation ที่ bake เป็น deterministic cache keyed ด้วย scene/solver/seed/version; random access โหลด checkpoint แล้ว simulate fixed steps ถึง frame ที่ขอ ไม่เริ่มจาก state ที่เหลือจาก preview

ห้าม `Math.random`, `Date.now`, RAF delta หรือ CSS transitions เป็นเวลาหลักของ capture Interactive preview ใช้ RAF ได้เฉพาะแปลง wall time เป็น frame แล้วเรียก evaluator เดียวกัน

## 6. Camera track contract ที่ต้อง implement

แต่ละ shot ต้องมี `camera_id`, `frame keys`, `eye_cm`, `target_cm`, `up`, `fov_deg`, `near_m`, `far_m`, aspect และ optional focus target ปฏิเสธ eye=target, up parallel view, invalid clipping planes และ nonfinite values

V1 ใช้ cubic Hermite position tracks ที่ระบุ tangents และ quaternion orientation/slerp หรือ target track ที่ไม่เกิด flip; FOV track interpolation แยก คำว่า smooth camera ไม่ได้แปลว่าใช้ easeInOut ทุกช็อต ต้องตรวจ screen velocity/jerk และ intentional whip exceptions

Adapter ของ raw renderer ต้อง map ไป F.cx/F.cy/F.cz และ yaw/pitch หรือ projection controls ที่มีจริงโดยเทียบ center ray กับ target vector; ห้ามเดา sign จากชื่อ field

Vertical 9:16 ใช้ composition ที่ author ใหม่ ไม่ crop 16:9 ตรงกลางแล้วถือว่า framing ผ่าน เก็บ output aspect ใน shot fingerprint และตรวจ hero/near foreground ไม่บัง hook

## 7. Shot lighting / color script

`look_state` ต้องมี shot ID, key direction/color/intensity, fill/bounce, practical source, rim policy, exposure, fog, palette และ revision ไม่ reuse mutable light object แล้วลืม reset ตอนข้ามช็อต

ค่าพิเศษของ s03 ต้องอยู่ใน s03 override เท่านั้น ส่วน global look เปลี่ยนต้อง invalidate ทุก shot ที่ใช้ profile อย่าอ้าง selective edit ถ้าซอร์สยังแชร์ mutable state

## 8. Character / contact bridge

V1 environment pilot ไม่ต้องสร้างคนใหม่ การรับตัวละครจาก Character Studio ภายหลังต้องมี asset revision, rig/bone mapping, scale/orientation, rest pose, contact points, material roles และ collider policy ที่ตรวจได้

Animation on twos ไม่ใช้กับ root/contact ทุก channel แบบเหมารวม ต้องล็อก planted foot ใน world space หรือแก้ root/contact ด้วย IK แล้วตรวจทุก output frame โดยเฉพาะ frame ระหว่าง held poses

Evaluate skinned vertices/instances ตาม frame จริงสำหรับ collision checks ไม่ใช้ rest mesh BVH แล้วประกาศว่า animated body ไม่ทะลุ Closed-mesh parity tests ไม่เหมาะกับ non-watertight cloth ทุกชนิด; เลือก surface-distance/capsule/triangle checks ให้ตรง representation และบันทึก coverage

Native Weave clips ขยับ visuals ไม่รับประกัน collider ติดตาม bones ตาม AGENTS.md ต้องตรวจ native behavior แยกจาก preview

## 9. Capture protocol

Production capture ใช้ local HTTP server บน loopback, paths ภายใน run directory และ resource preload ไม่ใช้ `file://` และไม่ปิด browser security เป็นมาตรฐาน

ลำดับ: read build receipt → verify hashes → start server → open target with capture mode → await ready → set output dimensions/DPR=1 → seekFrame(n) → capture canvas only → verify PNG dimensions/hash → write per-frame receipt → assemble → ffprobe → gate review

Headless Chrome ที่รายงาน SwiftShader ต้องติดป้าย SOFTWARE_WEBGL ไม่ปนกับ native GPU acceptance การใช้ Playwright ไม่ได้ระบุ GPU โดยตัวมันเอง

Resume ต้องตรวจครบว่า existing frame hash/build/frame/target ตรง ถ้า mismatched ให้ stale ไม่ข้ามเฟรมจากชื่อไฟล์อย่างเดียว Output staging มี `.partial` และ publish master receipt หลัง mux/probe ผ่าน

## 10. Audio / mux

เสียงเดิมเป็น input ที่ล็อกแล้ว ไม่สร้าง singing engine ใหม่ ไม่ trim VO เพื่อพอดี shot plan เก่า

ใช้ 48 kHz เมื่อ pipeline เลือกอัตรานี้ และระบุ sample rate จริงใน manifest การ map cue ไป sample ใช้ `round(frame * fps.den * sampleRate / fps.num)` พร้อมทดสอบคลาดเคลื่อนที่สำคัญ; ไม่บวก floating durations ทีละช็อตจน drift

ก่อน mux ตรวจจำนวนเฟรม, duration ตาม rational FPS, audio sample count และ picture lock ถ้า audio ยาวกว่าให้แก้ edit/extend plan อย่างชัดแจ้ง ห้ามใส่ `-shortest` เพื่อซ่อน mismatch

ตัวอย่างคำสั่ง assembly หลังตรวจครบแล้ว (ไม่ใช่คำสั่งที่ execute ในงานเอกสารนี้):

```bash
ffmpeg -framerate 24 -start_number 0 -i frames/%06d.png -i audio/locked.wav -map 0:v:0 -map 1:a:0 -c:v libx264 -pix_fmt yuv420p -c:a aac -movflags +faststart master.mp4
ffprobe -v error -count_frames -show_streams -show_format -of json master.mp4
```

ใช้ค่าจริงของ FPS/aspect/color pipeline และ inspect audio sync ไม่เติมสี metadata หรือ silence โดยไม่มีเหตุผลใน manifest

## 11. Native Oriverse boundary

ต้องตรวจ editor capability และอ่าน native skills ก่อนแก้ .weave อย่าประดิษฐ์ syntax shader/clip ใหม่จาก JavaScript หาก native ไม่รองรับ anime passes ให้รายงาน target unsupported/blocked และใช้ WebGL2 เป็น target ที่ตรวจของมันเอง ไม่กล่าวว่า native parity ผ่าน

CPU `chooseTarget` ปฏิเสธ native target โดยตั้งใจจนมี adapter ที่ตรวจจริง การปลด guard เป็นการเปลี่ยน feature ต้องมี tests และ evidence ใหม่
