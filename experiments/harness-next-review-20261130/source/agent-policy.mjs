import {overrideApproved} from './contract.mjs';
const nonempty=v=>typeof v==='string'&&v.trim().length>0;
const list=v=>Array.isArray(v)&&v.length>0&&v.every(nonempty)&&new Set(v).size===v.length;
/** Policy decision only. The host must enforce writes and keep its policy outside builder-writable scope. */
export function authorizePatch(p,c) {
  const reasons=[];
  if(c?.write_enabled!==true) reasons.push('WRITE_NOT_AUTHORIZED');
  if(!nonempty(p?.issue_id)||!nonempty(p?.hypothesis)||!nonempty(p?.expected_effect)) reasons.push('OBSERVABLE_HYPOTHESIS_REQUIRED');
  if(!nonempty(c?.revision)||p?.base_revision!==c.revision) reasons.push('STALE_BASE_REVISION');
  for(const [key,allowed] of [['files',c?.allowed_files],['target_ids',c?.allowed_targets],['evidence_ids',c?.evidence_ids],['categories',c?.allowed_categories]]) {
    if(!list(p?.[key])||!Array.isArray(allowed)||p[key].some(v=>!allowed.includes(v))) reasons.push('OUTSIDE_AUTHORIZED_'+key.toUpperCase());
  }
  if(p?.categories?.length!==1) reasons.push('ONE_CHANGE_CATEGORY_PER_EXPERIMENT');
  if(p?.files?.some(f=>c?.protected_files?.includes(f))) reasons.push('POLICY_OR_GATE_FILE_PROTECTED');
  if(!list(p?.retest_jobs)) reasons.push('RETEST_REQUIRED');
  if(!Array.isArray(p?.overrides)||p.overrides.some(o=>!overrideApproved(o))) reasons.push('UNREGISTERED_SHOT_OVERRIDE');
  return {allowed:reasons.length===0,reasons};
}
export function selectNextAction(history,policy={max_fix_rounds_per_issue:2,max_total_fix_rounds:5}) {
  if(!Array.isArray(history)||!Number.isSafeInteger(policy.max_fix_rounds_per_issue)||policy.max_fix_rounds_per_issue<1||!Number.isSafeInteger(policy.max_total_fix_rounds)||policy.max_total_fix_rounds<1) return {action:'ESCALATE',reason:'INVALID_HISTORY_OR_POLICY'};
  if(history.length===0) return {action:'CAPTURE_BASELINE',reason:'No observed baseline yet'};
  if(history.some(h=>!nonempty(h?.issue_id)||!['improved','unchanged','worse','blocked','resolved'].includes(h?.outcome))) return {action:'ESCALATE',reason:'INVALID_HISTORY'};
  const last=history.at(-1);
  if(last.outcome==='resolved') return {action:'REVIEW_CANDIDATE',reason:'Builder cannot self-approve'};
  if(history.length>=policy.max_total_fix_rounds) return {action:'ESCALATE',reason:'TOTAL_BUDGET_EXHAUSTED_NOT_ACCEPTANCE'};
  const issue=history.filter(h=>h.issue_id===last.issue_id);
  const n=policy.max_fix_rounds_per_issue;
  if(issue.length>=n&&issue.slice(-n).every(h=>['unchanged','worse','blocked'].includes(h.outcome))) return {action:'CHANGE_APPROACH',reason:'REPEATED_NON_IMPROVEMENT'};
  return {action:'PROPOSE_ONE_PATCH',reason:'Use observed defect and a single testable hypothesis'};
}
