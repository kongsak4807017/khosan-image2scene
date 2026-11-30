import test from 'node:test';
import assert from 'node:assert/strict';
import {runCases} from './cases.mjs';
const report = await runCases();
for (const c of report.controls) test(c.id+' control: '+c.name,()=>assert.equal(c.matched,true,JSON.stringify(c.actual)));
for (const f of report.findings) test(f.id+' safety expectation: '+f.name,()=>assert.equal(f.safety_expectation_met,true,JSON.stringify({expected:f.expected,actual:f.actual})));
// Four failures are intentionally preserved as open review findings. Do not convert them to passing tests by asserting the defect is correct.
