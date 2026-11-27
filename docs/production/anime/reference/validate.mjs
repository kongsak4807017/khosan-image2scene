#!/usr/bin/env node
/** Read-only validator. No rendering, network access or production file writes. */
import {readFileSync} from 'node:fs';
import {validateContract, stateAtFrame} from './contract.mjs';
try {
  if (process.argv.length > 3) throw new TypeError('Usage: node validate.mjs [contract.json]');
  const path = process.argv[2] ?? new URL('./pilot.contract.json', import.meta.url);
  const contract = validateContract(JSON.parse(readFileSync(path, 'utf8')));
  console.log(JSON.stringify({
    status:'REFERENCE_CONTRACT_VALID', binding_status:contract.binding_status,
    production_ready:false, renderer_executed:false,
    frame_count:contract.output.frame_count,
    duration_s:contract.output.frame_count*contract.output.fps.den/contract.output.fps.num,
    first:stateAtFrame(contract,0), last:stateAtFrame(contract,contract.output.frame_count-1)
  }, null, 2));
} catch (error) {
  console.error(JSON.stringify({status:'INVALID_REFERENCE_CONTRACT', error:error.message}));
  process.exitCode = 1;
}
