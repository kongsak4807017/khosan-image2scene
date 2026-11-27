import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';

// Dynamic import keeps the initial RED run an assertion about a missing deliverable.
let api;
try { api = await import('./contract.mjs'); } catch (e) {
  if (e.code !== 'ERR_MODULE_NOT_FOUND') throw e;
}
test('reference contract module exists', () => assert.ok(api, 'contract.mjs has not been implemented'));
if (api) {
  const {validateContract, stateAtFrame, weaveToGl, glToWeave,
    encodeId24, decodeId24, random01, resolveStyleRole, chooseTarget, assessGates} = api;
  const fixture = JSON.parse(readFileSync(new URL('./pilot.contract.json', import.meta.url), 'utf8'));
  const clone = () => structuredClone(fixture);
  test('valid authored fixture is accepted without claiming scene integration', () => {
    assert.equal(validateContract(fixture), fixture);
    assert.equal(fixture.binding_status, 'UNBOUND_DESIGN_FIXTURE');
  });
  for (const [name, mutate] of [
    ['unknown root field', x => {x.typo = 1;}],
    ['wrong schema', x => {x.schema = 'other';}],
    ['invalid output integer', x => {x.output.width = 1.5;}],
    ['zero fps denominator', x => {x.output.fps.den = 0;}],
    ['unsafe frame count', x => {x.output.frame_count = Number.MAX_SAFE_INTEGER;}],
    ['bad revision', x => {x.source_revision = 'HEAD';}],
    ['duplicate shot ID', x => {x.shots[1].id = x.shots[0].id;}],
    ['shot gap', x => {x.shots[1].start_frame++;}],
    ['shot overlap', x => {x.shots[1].start_frame--;}],
    ['last frame mismatch', x => {x.shots.at(-1).end_frame--;}],
    ['zero pose hold', x => {x.shots[0].pose_hold = 0;}],
    ['missing camera', x => {x.shots[0].camera_id = '';}],
    ['unknown role', x => {x.material_roles.Wood = 'painted_everything';}],
    ['unknown object role', x => {x.object_roles.Door = 'invalid';}],
    ['duplicate event', x => {x.events.push({...x.events[0]});}],
    ['event after final frame', x => {x.events[0].frame = x.output.frame_count;}],
    ['non-finite setting', x => {x.profile.ink_width_px = Infinity;}],
    ['unrecognized profile option', x => {x.profile.bloom = true;}],
    ['wrong coordinate contract', x => {x.coordinates.authoring = 'm_yup';}],
  ]) {
    test(`reject ${name}`, () => { const x = clone(); mutate(x); assert.throws(() => validateContract(x)); });
  }
  test('half-open shots and phase reset on an odd frame cut', () => {
    const x = clone(); x.shots[0].end_frame = 73; x.shots[1].start_frame = 73;
    assert.equal(stateAtFrame(x, 72).shot_id, 's01');
    assert.equal(stateAtFrame(x, 73).shot_id, 's02');
    assert.equal(stateAtFrame(x, 74).pose_frame, 73);
    assert.equal(stateAtFrame(x, 75).pose_frame, 75);
  });
  test('camera clock continues while pose clock holds', () => {
    assert.equal(stateAtFrame(fixture, 1).pose_frame, 0);
    assert.equal(stateAtFrame(fixture, 1).world_time_s, 1 / 24);
  });
  test('rational FPS is respected', () => {
    const x = clone(); x.output.fps = {num: 24000, den: 1001};
    assert.equal(stateAtFrame(x, 24).world_time_s, 1.001);
  });
  test('random-order evaluation returns the same state and does not mutate input', () => {
    const before = JSON.stringify(fixture);
    const sequential = Array.from({length: 360}, (_, n) => stateAtFrame(fixture, n));
    for (let n = 359; n >= 0; n--) assert.deepEqual(stateAtFrame(fixture, n), sequential[n]);
    assert.equal(JSON.stringify(fixture), before);
  });
  test('events are evaluated from absolute frame, sorted and not accumulated', () => {
    const x = clone(); x.events.reverse();
    assert.deepEqual(stateAtFrame(x, 0).active_events, []);
    assert.deepEqual(stateAtFrame(x, 359).active_events, ['door_begin', 'door_open']);
    assert.deepEqual(stateAtFrame(x, 0).active_events, []);
  });
  test('reject out-of-range and fractional frame requests', () => {
    for (const frame of [-1, 360, 0.5, NaN, Infinity]) assert.throws(() => stateAtFrame(fixture, frame));
  });
  test('coordinate mapping preserves orientation and converts cm to m once', () => {
    assert.deepEqual(weaveToGl([100, 200, 300]), [1, 3, -2]);
    assert.deepEqual(glToWeave([1, 3, -2]), [100, 200, 300]);
    for (const v of [[0,0,0], [-12.5, 23, -9], [2000, 0, 120]]) {
      const back = glToWeave(weaveToGl(v));
      v.forEach((n, i) => assert.ok(Math.abs(back[i] - n) < 1e-9));
    }
    assert.throws(() => weaveToGl([1,2]));
    assert.throws(() => weaveToGl([1,2,NaN]));
  });
  test('24-bit IDs survive byte packing including values unsafe for half floats', () => {
    for (const id of [0, 1, 2049, 65535, 65536, 0xabcdef, 0xffffff]) {
      assert.equal(decodeId24(encodeId24(id)), id);
    }
    assert.deepEqual(encodeId24(0xabcdef), [171,205,239]);
    for (const id of [-1, 0x1000000, 1.5, NaN]) assert.throws(() => encodeId24(id));
    for (const x of [[0,0], [256,0,0], [-1,0,0], [0,0,0.1]]) assert.throws(() => decodeId24(x));
  });
  test('stateless RNG is bounded, repeatable and separates keys', () => {
    const seen = new Set();
    for (let i=0; i<100; i++) {
      const x = random01(17, 42, i);
      assert.equal(x, random01(17,42,i)); assert.ok(x >= 0 && x < 1); seen.add(x);
    }
    assert.ok(seen.size > 95);
    assert.notEqual(random01(17,42,1), random01(17,43,1));
    assert.throws(() => random01(-1,42,1));
  });
  test('exact object override beats material; no silent default role', () => {
    assert.equal(resolveStyleRole(fixture, 'Door', 'Wood'), 'hero_prop');
    assert.equal(resolveStyleRole(fixture, 'Wall', 'Wood'), 'painted_environment');
    assert.throws(() => resolveStyleRole(fixture, 'Unknown', 'Unknown'));
  });
  test('capabilities reject unsupported native and do not silently certify LDR', () => {
    const caps = {webgl2:true, max_draw_buffers:4, max_color_attachments:4, float_color:true};
    assert.equal(chooseTarget('raw_webgl2', caps, true), 'anime_hdr');
    assert.throws(() => chooseTarget('raw_webgl2', {...caps,float_color:false}, true));
    assert.equal(chooseTarget('raw_webgl2', {...caps,float_color:false}, false), 'anime_ldr_preview');
    assert.throws(() => chooseTarget('oriverse_native', caps, true));
    assert.throws(() => chooseTarget('raw_webgl2', {...caps,max_draw_buffers:3}, true));
    assert.throws(() => chooseTarget('raw_webgl2', {...caps,webgl2:false}, false));
  });
  test('gate policy fails closed; structural checks cannot authenticate evidence', () => {
    const revision = fixture.source_revision;
    const ids = ['Source','Shape','Surface','Motion','Interaction','Performance','Revision'];
    const gates = ids.map(gate_id => ({gate_id, status:'VERIFIED', revision,
      evidence:[{path:'qa/frame.png',sha256:'a'.repeat(64)}]}));
    assert.equal(assessGates(gates, revision, true).policy_ready, true);
    assert.equal(assessGates(gates, revision, true).artifacts_verified, false);
    assert.equal(assessGates([], revision, true).policy_ready, false);
    const missing = structuredClone(gates); missing[1].evidence = [];
    assert.equal(assessGates(missing, revision, true).policy_ready, false);
    const stale = structuredClone(gates); stale[0].revision = 'b'.repeat(40);
    assert.equal(assessGates(stale, revision, true).policy_ready, false);
    const duplicate = [...gates, {...gates[0]}];
    assert.equal(assessGates(duplicate, revision, true).policy_ready, false);
    const stat = structuredClone(gates); stat[3].status = 'N/A - Static Scene'; stat[3].evidence=[];
    assert.equal(assessGates(stat, revision, false).policy_ready, true);
    assert.equal(assessGates(stat, revision, true).policy_ready, false);
    const invalidNA = structuredClone(gates); invalidNA[1].status = 'N/A - Static Scene';
    assert.equal(assessGates(invalidNA, revision, false).policy_ready, false);
  });
}
