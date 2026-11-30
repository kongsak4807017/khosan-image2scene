#!/usr/bin/env node
import {runCases} from './cases.mjs';
const report = await runCases();
console.log(JSON.stringify(report,null,2));
if (report.controls.some(c=>!c.matched)) process.exitCode=2;
else if (process.argv.includes('--enforce') && report.findings.some(f=>!f.safety_expectation_met)) process.exitCode=1;
// Without --enforce, exit 0 means reproduction completed, NOT that the harness is safe.
