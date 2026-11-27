# 03 — Renderer & GLSL Specification

**สถานะ:** design specification พร้อม code recipes; GLSL ในเอกสารนี้ยังไม่ถูก compile/test บน GPU ในรอบเอกสาร อย่าคัดไปเปิด production โดยข้าม ANM-03–06

## 1. Render graph ที่เสนอ

```text
same geometry + deterministic FrameState
  ├─ existing shadow/sky occlusion
  └─ opaque cel G-buffer (4 color targets + depth)
       → optional selective paint (ping)
       → controlled ink (pong)
       → depth-aware atmosphere
       → forward transparent / graphic FX
       → optional restrained bloom
       → linear grade → output transfer → capture canvas
```

PBR path ไม่ผ่าน anime post passes; shader A/B ต้องใช้ geometry/camera เดียวกันในแต่ละ variant จึงบอกสาเหตุคุณภาพเปลี่ยนได้

## 2. G-buffer contract (KHOSAN proposal ไม่ใช่การคัด layout ต้นแบบ)

| Attachment | HDR format | Contents | Filtering |
|---|---|---|---|
| 0: color | RGBA16F | scene-linear RGB; A=opaque coverage | LINEAR สำหรับ color post |
| 1: normalPaint | RGBA16F | view-space signed normal XYZ; A=paint mask | NEAREST สำหรับ data |
| 2: objectRole | RGBA8 | RGB=object 24-bit ID bytes; A=role ID/255 | NEAREST |
| 3: partMaterial | RGBA8 | RGB=part 24-bit ID bytes; A=material slot/255 | NEAREST |
| depth | DEPTH_COMPONENT24 | device depth 0..1; clear=1 | NEAREST |

Sky/background clear object/part=0 และ coverage=0 แยกจาก opaque world ฝน/หมอก/transparent FX ไม่เขียน ID/depth โดยไม่มี policy ใน ANM-06

LDR preview ใช้ RGBA8 color และ normal encoded `N*.5+.5`; shader variant ต้อง decode ให้ตรง ห้ามใช้ signed normal formula ของ HDR กับ LDR texture

ไม่ใช้ half-float เก็บ 24-bit IDs; ไม่ blend, dither, MSAA-resolve, gamma-correct หรือ linear-filter ID buffers ตั้ง `gl.disable(gl.BLEND)`, `gl.disable(gl.DITHER)` ใน data pass และ restore state ก่อน pass อื่น

## 3. Capability and allocation sequence

1. ตรวจ WebGL2 context, MAX_DRAW_BUFFERS >= 4 และ MAX_COLOR_ATTACHMENTS >= 4
2. ตรวจ EXT_color_buffer_float สำหรับ HDR
3. ตรวจ MAX_TEXTURE_SIZE/RENDERBUFFER_SIZE กับ internal dimensions
4. สร้าง textures + DEPTH_COMPONENT24 + FBO แล้ว `drawBuffers` ให้สอดคล้อง fragment locations
5. `checkFramebufferStatus` ต้อง FRAMEBUFFER_COMPLETE; getExtension ผ่านยังไม่พอ
6. Clear แต่ละ attachment ด้วยค่าที่กำหนด ตรวจ `gl.getError` ที่ init/QA ไม่บังคับ sync ทุก production draw
7. หาก fail ให้คืน error receipt ไม่คืน canvas ดำที่ถูกนับเป็นสำเร็จ

`drawBuffers` เป็น framebuffer state และ float renderability ต้องตรวจตาม [MDN drawBuffers](https://developer.mozilla.org/en-US/docs/Web/API/WebGL2RenderingContext/drawBuffers) และ [EXT_color_buffer_float](https://developer.mozilla.org/en-US/docs/Web/API/EXT_color_buffer_float)

## 4. Shader interface และ ID packing

GLSL ES 3.00 fragment variant ต้องประกาศ `#version 300 es`, highp float/int, ตำแหน่ง outputs ชัดเจน ตัวอย่างส่วนที่ต้องทดสอบ:

```glsl
layout(location=0) out vec4 outColor;
layout(location=1) out vec4 outNormalPaint;
layout(location=2) out vec4 outObjectRole;
layout(location=3) out vec4 outPartMaterial;
uniform highp uint uObjectId;
uniform highp uint uPartId;
uniform int uStyleRole;
uniform int uMaterialSlot;
vec3 id24ToRGB(uint id) {
  return vec3(float((id >> 16u) & 255u),
              float((id >> 8u) & 255u),
              float(id & 255u)) / 255.0;
}
uint rgbToId24(vec3 rgb) {
  uvec3 b = uvec3(floor(clamp(rgb,0.0,1.0)*255.0 + 0.5));
  return (b.r << 16u) | (b.g << 8u) | b.b;
}
// Called after actual material evaluation and lighting:
void writeAnimeGBuffer(vec3 linearColor, vec3 viewNormal, float paintMask) {
  outColor = vec4(linearColor,1.0);
  outNormalPaint = vec4(normalize(viewNormal),clamp(paintMask,0.0,1.0));
  outObjectRole = vec4(id24ToRGB(uObjectId),float(uStyleRole)/255.0);
  outPartMaterial = vec4(id24ToRGB(uPartId),float(uMaterialSlot)/255.0);
}
```

ID uniforms ต่อ draw ต้องถูกตั้งก่อนทุก draw range; ใช้ `uniform1ui` กับ uint ไม่ใช่ float การอ่าน ID ใช้ texelFetch หรือ nearest sampling ณ pixel centers

## 5. Cel shading

Design starting point: 2 tone สำหรับวัสดุหลัก, shadow floor 0.32, threshold 0.55 เป็นค่าตั้งต้นเชิงศิลป์ ไม่ใช่ physical truth

```glsl
float celFactor(float ndotl, float threshold, float edgeWidth, float shadowFloor) {
  float w = max(edgeWidth,0.0001);
  float band = smoothstep(threshold-w,threshold+w,clamp(ndotl,0.0,1.0));
  return mix(shadowFloor,1.0,band);
}
```

ใช้ normal/light ใน coordinate space เดียวกัน `edgeWidth` จาก derivative หรือค่าที่เหมาะกับ output; จัด shadow visibility แยกก่อนรวม ambient/bounce เพื่อไม่ให้แสงเงาสั่นหรือเทาดำทั่วฉาก

Palette colors เข้าระบบเป็น linear values วัสดุโลหะ/กระจก/ผิวคนอาจมี highlight policy ต่างกัน ห้ามเอา specular สีขาวกว้างแบบพลาสติกครอบทุกวัสดุ ห้ามเปลี่ยน roughness ของ realistic profile เป็นผลข้างเคียง

Preserve tSh/tVol เป็น inputs แต่ควบคุมวิธี quantize ใน anime variant อย่าเพิ่ม shadow band ให้ทุกแหล่งแสงจนจำนวน tone คุมไม่ได้

## 6. Object-anchored surface strokes

สร้าง stroke field ใน material stage ก่อน post filter ด้วย local/rest position ไม่ใช้ gl_FragCoord เป็นจุดยึดลายไม้หรือรอยสึก

```glsl
// pLocalMeters must be in a documented local/rest coordinate system.
float restrainedWoodStroke(vec3 pLocalMeters, float seedPhase) {
  float coarse = sin(pLocalMeters.x*7.0 + seedPhase);
  float fine = sin(pLocalMeters.x*71.0 + pLocalMeters.y*2.0 + seedPhase);
  float footprint = max(length(fwidth(pLocalMeters)),0.00001);
  float fineWeight = 1.0-smoothstep(0.008,0.025,footprint);
  return 1.0 + 0.025*coarse + 0.012*fine*fineWeight;
}
```

นี่เป็น minimal mathematical recipe เพื่อแสดง coordinate/LOD discipline ไม่ใช่ gouache engine สำเร็จหรือคุณภาพเทียบต้นแบบ ต้องเพิ่ม stroke direction, edge wear และ distribution จาก design review ไม่ยกระดับ sine stripes ให้เป็นหลักฐานงานศิลป์

Multi-scale texture/Heitz และ texture bombing ใช้ได้เมื่อไม่ลบมวลสี/ไม่เกิด high-frequency crawl ค่ารายละเอียดเล็กต้องลดด้วย footprint/distance; geometry bevel ไม่ควรถูกแทนด้วย painted edge

## 7. Selective painterly pass

เปิดเฉพาะ role 1/4 หรือ mask ที่อนุมัติ; hero prop/character ไม่ผ่าน blur โดยปริยาย

Algorithm V1 ที่ต้องทำ:

- อ่าน center color, object ID, material slot, view normal, reconstructed depth และ paint mask
- candidate tap รับได้เมื่อ object/material เหมือน center, depth difference ต่ำกว่า configured relative threshold และ normal dot สูงกว่า threshold
- สะสม weighted color + second moment เฉพาะ taps ที่ผ่าน mask; minimum count ไม่ครบให้ใช้ center
- ผสมผลด้วย paint_strength และ center mask ไม่เปลี่ยน data buffers
- ปฏิเสธ taps ข้าม foreground/sky และไม่ sample texture ที่กำลังเป็น draw destination
- preview radius เริ่ม 1–2 output px; final ต้องออกแบบใหม่จาก motion review ไม่เพิ่ม radius ตาม resolution อย่างไร้ขอบเขต

ใช้ Kawahara/anisotropic filtering เป็นทางเลือก ไม่ใช่ข้อบังคับว่าเปิดแล้วสวย รอยพู่กันหลักควรอยู่บนผิว ถ้าต้องใช้ temporal history ภายหลังต้องเพิ่ม reprojection, disocclusion และ reset per cut; V1 ไม่ใช้ history เพื่อคง random-access capture

## 8. Ink pass

แยก edge classes:

1. silhouette: object ID เปลี่ยนและมี depth ordering ที่อ่านได้
2. structural edge: part/depth/normal เปลี่ยนตาม material policy
3. decorative stroke: authored material ไม่ใช่ post detection ของทุก normal seam

ระยะ sampling = desired_output_px × internalScale / internalResolution; ระบุ width เป็น output pixels เพื่อไม่ให้เพิ่ม render scale แล้วเส้นหนาขึ้นเอง

ตัวอย่าง edge math (normal ต้อง normalize แล้ว):

```glsl
float normalEdge(vec3 a, vec3 b, float lowCos, float highCos) {
  float d = clamp(dot(a,b),-1.0,1.0);
  return 1.0-smoothstep(lowCos,highCos,d);
}
float relativeDepthEdge(float a, float b, float nearM, float low, float high) {
  float delta = abs(a-b)/max(min(a,b),nearM);
  return smoothstep(low,high,delta);
}
```

`lowCos < highCos` และ `low < high`; ห้ามใช้ smoothstep ที่ขอบกลับด้าน เพราะผลไม่ได้ถูกกำหนดให้เป็น inverse ramp ใช้ `1.0-smoothstep(...)` เมื่ออยากกลับทิศ

เก็บ ink policy per material/role: silhouette width, crease enable, normal threshold, depth threshold, maximum opacity และ ink tint ใบหน้าใช้รายละเอียดน้อยกว่าผนัง ไม่ตัดเส้นรอยต่อ triangulation

## 9. Depth reconstruction

ไม่เทียบความต่างของ device depth เป็นเมตรตรง ๆ สำหรับ perspective กล้อง:

```glsl
vec3 viewPosition(vec2 uv, float depth01, mat4 invProjection) {
  vec4 p = invProjection*vec4(uv*2.0-1.0,depth01*2.0-1.0,1.0);
  return p.xyz/p.w;
}
// For conventional OpenGL view space looking down -Z:
// float depthMeters = -viewPosition(uv,depth01,invProjection).z;
```

ต้องจัด UV origin ให้ตรง FBO (ล่างซ้าย) และ screenshot (อาจกลับแกน Y) ตรวจด้วย calibrated plane; near/far ในแต่ละช็อตอยู่ใน receipt Background depth=1 ให้ branch sky ไม่ normalize zero normal

## 10. Atmosphere / transparency / FX

Fog ใช้ความลึกจริงและ source light ที่มีเหตุผล ไม่ทำให้มวลสีหลุด; transparent water/glass/particles แยก forward pass หลัง opaque ink ตาม shot policy

ถ้าต้องให้แก้วบังหมึกวัตถุหลังแก้ว ต้องออกแบบ coverage/transmittance ไม่หวังให้ ID pass แบบ opaque แก้ทั้งหมด ห้าม alpha blend IDs ทับกัน

Graphic FX เป็น geometry/shape ที่กำกับเวลาได้: streaks, planar shock rings, stylized smoke; ไม่ใช้ particles นับพันแทน staging และไม่ซ่อนเท้า/มือที่ต้องตรวจ contact

## 11. Output color และ grade

Lighting/paint/bloom อยู่ scene-linear; grade ตาม approved look; output transfer ครั้งเดียวก่อน capture หาก pipeline เดิมทำแล้วให้ reuse ไม่ซ้ำ

```glsl
vec3 linearToSrgb(vec3 c) {
  c=max(c,vec3(0.0));
  vec3 low=12.92*c;
  vec3 high=1.055*pow(c,vec3(1.0/2.4))-0.055;
  return mix(high,low,lessThanEqual(c,vec3(0.0031308)));
}
```

อย่า gamma-correct normals/IDs/depth หรือเรียก output transfer ทั้ง shader และ compositing ซ้ำ บันทึก image sequence transfer/color metadata และ FFmpeg output tags ให้สอดคล้องกับการแปลงจริง ไม่ติดป้าย Rec.709 โดยไม่รู้ต้นทาง

## 12. Performance / lifecycle

ประมาณการขั้นต่ำของ HDR targets ชุดนี้: color8 + normal8 + IDs4+4 + depth4 + ping8+pong8 = 44 bytes/pixel ไม่รวม shadow/bloom/driver overhead ที่ 1920×1080 ราว 87 MiB และ 3840×2160 ราว 348 MiB จึงห้ามเปิด 2× supersampling ที่ 4K โดยไม่คำนวณ budget

บันทึก allocate/resize/dispose/context-loss behavior ใช้ bounded resolution; ไม่สร้าง textures ทุกเฟรม; dispose target เก่าเมื่อ resize และ rebuild หลัง context restore อย่างมี state reset

QA ต้องมี FBO completeness, ID readback, normal orientation, occlusion, role masks, output gray ramp และ repeated resize/context recreation ไม่ใช้ FPS เดี่ยวเป็นหลักฐานว่าภาพไม่ผิด
