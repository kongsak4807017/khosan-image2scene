// Experimental GLSL ES 3.00 FRAGMENT helper; no #version/main so it may be
// embedded in FS_SOLID only after native compile + visual review.
// Input sampler must yield LINEAR RGB albedo with REPEAT + mipmaps. Do not
// use the existing tD slope/height/mottling data as if it were albedo.
// Offset-only (no rotation), isotropic natural materials only.
// This is mean/variance compensation, NOT full histogram-preserving synthesis.
#ifndef IMAGE2SCENE_TB_STOCHASTIC_ALBEDO
#define IMAGE2SCENE_TB_STOCHASTIC_ALBEDO

vec2 tbHashOffset(ivec2 cell, uint seed) {
  uvec2 q = uvec2(cell);
  uint h = (q.x * 0x8da6b343u) ^ (q.y * 0xd8163841u) ^ seed;
  h ^= h >> 16u;
  h *= 0x7feb352du;
  h ^= h >> 15u;
  h *= 0x846ca68bu;
  h ^= h >> 16u;
  return vec2(float(h & 65535u), float(h >> 16u)) / 65536.0;
}

vec3 tbStochasticAlbedo(sampler2D albedo, vec2 uv, vec3 meanLinear,
                       uint seed, float varianceStrength) {
  // Derivatives of the continuous UV must be evaluated BEFORE the random
  // offset/grid branch. Caller must not invoke in nonuniform control flow.
  vec2 dx = dFdx(uv), dy = dFdy(uv);
  vec2 grid = vec2(uv.x - uv.y * 0.57735026919,
                  uv.y * 1.15470053838);
  ivec2 cell = ivec2(floor(grid));
  vec2 f = fract(grid);
  ivec2 a, b, c;
  vec3 w;
  if (f.x + f.y <= 1.0) {
    a = cell; b = cell + ivec2(1, 0); c = cell + ivec2(0, 1);
    w = vec3(1.0 - f.x - f.y, f.x, f.y);
  } else {
    a = cell + ivec2(1, 1); b = cell + ivec2(0, 1); c = cell + ivec2(1, 0);
    w = vec3(f.x + f.y - 1.0, 1.0 - f.x, 1.0 - f.y);
  }
  vec3 ca = textureGrad(albedo, uv + tbHashOffset(a, seed), dx, dy).rgb;
  vec3 cb = textureGrad(albedo, uv + tbHashOffset(b, seed), dx, dy).rgb;
  vec3 cc = textureGrad(albedo, uv + tbHashOffset(c, seed), dx, dy).rgb;
  float gain = mix(1.0, inversesqrt(max(dot(w, w), 1e-6)),
                   clamp(varianceStrength, 0.0, 1.0));
  vec3 centered = w.x * (ca - meanLinear) + w.y * (cb - meanLinear)
                + w.z * (cc - meanLinear);
  return clamp(meanLinear + gain * centered, 0.0, 1.0);
}
#endif
