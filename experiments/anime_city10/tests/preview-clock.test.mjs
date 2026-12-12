import test from 'node:test';
import assert from 'node:assert/strict';
let api;
try { api = await import('../preview/clock.mjs'); }
catch (e) { if (e.code !== 'ERR_MODULE_NOT_FOUND') throw e; }
test('preview clock exists', () => assert.ok(api, 'preview/clock.mjs is not implemented'));
if (api) {
  test('24 fps and exactly 240 addressable frames', () => {
    assert.equal(api.frameForElapsed(0,0),0);
    assert.equal(api.frameForElapsed(0,1000),24);
    assert.equal(api.frameForElapsed(0,3000),72);
    assert.equal(api.frameForElapsed(0,7000),168);
    assert.equal(api.frameForElapsed(0,10000),239);
    assert.equal(api.frameForElapsed(0,60000),239);
  });
  test('resume continues from held frame', () => {
    assert.equal(api.frameForElapsed(71,1000),95);
    assert.equal(api.frameForElapsed(239,1000),239);
  });
  test('invalid input cannot corrupt timeline', () => {
    for (const f of [-1,240,1.2,NaN,'1']) assert.throws(()=>api.frameForElapsed(f,0));
    for (const t of [-1,NaN,Infinity,'100']) assert.throws(()=>api.frameForElapsed(0,t));
  });
  test('shot selection is half open',()=>{
    for (const [f,s] of [[0,0],[71,0],[72,1],[167,1],[168,2],[239,2]]) assert.equal(api.shotForFrame(f),s);
  });
}
