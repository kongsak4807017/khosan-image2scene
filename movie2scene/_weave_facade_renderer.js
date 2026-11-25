// Loaded inside the existing WebGL2 template for a Weave façade build.
let weaveDraws = [];
let weaveVertices, weaveIndices, weaveIdMode = null;
let weaveOrbit;

function startWeaveOrbit() {
  const target = POSES[activePose].slice(3, 6);
  const dx = F.cx - target[0], dz = F.cz - target[2];
  const distance = Math.hypot(dx, dz);
  weaveOrbit = {
    target, distance, angle: Math.atan2(dx, dz),
    yawOffset: F.yaw - Math.atan2(-dx, dz),
    pitchOffset: F.pit - Math.atan2(target[1] - F.cy, distance),
  };
}

function advanceWeaveOrbit(dt) {
  const orbit = weaveOrbit;
  orbit.angle += dt * 0.36;
  const dx = Math.sin(orbit.angle) * orbit.distance;
  const dz = Math.cos(orbit.angle) * orbit.distance;
  F.cx = orbit.target[0] + dx;
  F.cz = orbit.target[2] + dz;
  F.yaw = Math.atan2(-dx, dz) + orbit.yawOffset;
  F.pit = Math.atan2(orbit.target[1] - F.cy, orbit.distance) + orbit.pitchOffset;
}
const weavePointToGl = ([x, y, z]) => [x * 0.01, z * 0.01, -y * 0.01];

function appendWeaveShape(builder, shape, slot, sourceOrigin) {
  if (shape.type === "array") {
    let origins = [sourceOrigin];
    for (const [count, offset] of shape.axes) {
      origins = origins.flatMap(origin => Array.from({length: count}, (_, i) =>
        origin.map((coordinate, axis) => coordinate + offset[axis] * i)));
    }
    for (const origin of origins) appendWeaveShape(builder, shape.shape, slot, origin);
    return;
  }

  if (shape.type === "transform") {
    const first = builder.v.length;
    appendWeaveShape(builder, shape.shape, slot, [0, 0, 0]);
    const pivot = weavePointToGl(sourceOrigin.map((v, i) => v + shape.offset[i]));
    const angle = shape.yaw * Math.PI / 180;
    const c = Math.cos(angle), s = Math.sin(angle);
    for (let i = first; i < builder.v.length; i += 14) {
      const [x, y, z, nx, , nz] = builder.v.slice(i, i + 6);
      builder.v[i] = c*x + s*z + pivot[0];
      builder.v[i + 1] = y + pivot[1];
      builder.v[i + 2] = -s*x + c*z + pivot[2];
      builder.v[i + 3] = c*nx + s*nz;
      builder.v[i + 5] = -s*nx + c*nz;
    }
    return;
  }

  const [ox, oy, oz] = weavePointToGl(sourceOrigin);
  if (shape.type === "box") {
    const first = builder.v.length;
    const [sx, sy, sz] = shape.size;
    builder.bevelBox(0, 0, 0, sx * 0.01, sz * 0.01, sy * 0.01, shape.bevel * 0.01, slot);
    const center = weavePointToGl(shape.center);
    const pitch = shape.pitch * Math.PI / 180;
    const c = Math.cos(pitch), s = Math.sin(pitch);
    // Native rotate_y in centimeter Z-up space maps to negative GL Z rotation.
    for (let i = first; i < builder.v.length; i += 14) {
      const [x, y, z, nx, ny] = builder.v.slice(i, i + 5);
      builder.v[i] = c*x + s*y + center[0] + ox;
      builder.v[i + 1] = -s*x + c*y + center[1] + oy;
      builder.v[i + 2] = z + center[2] + oz;
      builder.v[i + 3] = c*nx + s*ny;
      builder.v[i + 4] = -s*nx + c*ny;
    }
    return;
  }
  if (shape.type === "cage") {
    const points = shape.points.map(weavePointToGl);
    for (const face of shape.faces) {
      for (let i = 1; i + 1 < face.length; i++) {
        builder.addTri(points[face[0]], points[face[i]], points[face[i + 1]], slot, 0, ox, oy, oz);
      }
    }
    return;
  }
  if (shape.type === "sweep") {
    builder.sweep(shape.points.map(weavePointToGl), shape.width * 0.01, shape.height * 0.01,
      null, true, slot, 0, ox, oy, oz);
    return;
  }
  throw new Error("Unsupported Weave geometry: " + shape.type);
}

function rebuildWeaveGeometry(dims) {
  const solid = new ProcMeshBuilder();
  weaveDraws = [];
  const parts = SCENE_CFG.weaveFacade.parts;
  for (const item of parts) {
    const start = solid.i.length;
    const firstVertex = solid.v.length;
    appendWeaveShape(solid, item.shape, item.slot, item.origin);
    const bounds = [Infinity, Infinity, -Infinity, -Infinity];
    for (let i = firstVertex; i < solid.v.length; i += 14) {
      const x = solid.v[i], z = solid.v[i + 2];
      bounds[0] = min(bounds[0], x); bounds[1] = min(bounds[1], z);
      bounds[2] = max(bounds[2], x); bounds[3] = max(bounds[3], z);
    }
    weaveDraws.push({item, start, count: solid.i.length - start, bounds});
  }
  // Keep exactly the Float32 vertices and index stream submitted to the GPU.
  weaveVertices = new Float32Array(solid.v);
  weaveIndices = new Uint32Array(solid.i);
  const empty = new ProcMeshBuilder();
  uploadSolidGeometry([null, solid, empty, empty, empty, empty]);
  COLLIDERS = [];
  if (SCENE_CFG.weaveFacade.cinema) indexCinemaParts();
  surfaceNetCount = gravelChunks = foliageBlades = leafInstanceCount = 0;
  rebuildVolumetricSkylight(dims);
  updateManifestStats();
}

function drawWeaveIds() {
  const location = gl.getUniformLocation(pSolid, "u_weave_pick");
  for (const {item, start, count} of weaveDraws) {
    gl.uniform1i(location, weaveIdMode === "part" ? item.part_pick : item.object_pick);
    gl.drawElements(gl.TRIANGLES, count, gl.UNSIGNED_INT, start * 4);
  }
  gl.uniform1i(location, 0);
}

function supportFromWeaveMesh(xCm, yCm, ceilingCm, owner = null) {
  if (![xCm, yCm, ceilingCm].every(Number.isFinite)) throw new Error("Invalid Weave probe point");
  const [x, ceiling, z] = weavePointToGl([xCm, yCm, ceilingCm]);
  let closest = null;
  const slip = 1e-6;
  for (const {item, start, count, bounds} of weaveDraws) {
    if (!item.collision || (owner !== null && item.owner !== owner)) continue;
    if (x < bounds[0] - slip || z < bounds[1] - slip || x > bounds[2] + slip || z > bounds[3] + slip) continue;
    for (let i = start; i < start + count; i += 3) {
      const a = weaveIndices[i]*14, b = weaveIndices[i + 1]*14, c = weaveIndices[i + 2]*14;
      const ax = weaveVertices[a], az = weaveVertices[a + 2];
      const ux = weaveVertices[b] - ax, uz = weaveVertices[b + 2] - az;
      const vx = weaveVertices[c] - ax, vz = weaveVertices[c + 2] - az;
      const determinant = ux*vz - uz*vx;
      // Faces pointing upward have negative projected winding in XZ.
      if (determinant >= -1e-12) continue;
      const px = x - ax, pz = z - az;
      const u = (px*vz - pz*vx) / determinant, v = (ux*pz - uz*px) / determinant;
      if (u < -slip || v < -slip || u + v > 1 + slip) continue;
      const h = (1-u-v)*weaveVertices[a + 1] + u*weaveVertices[b + 1] + v*weaveVertices[c + 1];
      if (h <= ceiling + slip && (closest === null || h * 100 > closest.z_cm)) {
        closest = {owner: item.owner, part: item.id, z_cm: h * 100};
      }
    }
  }
  return closest;
}

window.setWeaveIdPass = mode => {
  if (mode !== null && mode !== "object" && mode !== "part") throw new Error("Use object, part, or null");
  weaveIdMode = mode;
  return window.setSemanticIdPass(mode !== null);
};
window.getWeaveFacade = () => ({
  source_sha256: SCENE_CFG.weaveFacade.source_sha256,
  parts: weaveDraws.map(({item, count}) => ({
    id: item.id, owner: item.owner, object_pick: item.object_pick, part_pick: item.part_pick,
    material: item.material, material_slot: item.slot, collision: item.collision, triangles: count / 3,
  })),
});
window.probeWeaveSupport = supportFromWeaveMesh;
