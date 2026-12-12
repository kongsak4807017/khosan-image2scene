# Review-only scope

Read README_TH.md and REVIEW_TH.md first. Root repository rules still apply.

- This directory is a focused AI self-review, not a production integration or independent acceptance.
- source/ is an unchanged snapshot of seven modules from the attached 0.1.0-draft. Preserve it for reproducibility; implement future fixes in a separate candidate directory or commit with new provenance.
- Review fixtures are synthetic and must never enter native evidence storage.
- Four safety tests intentionally fail. Do not invert their assertions, skip them or change thresholds to claim a fix.
- No production renderer, asset, voice, release, scheduling or global agent-policy changes are authorized by this review artifact.
- GitHub publication of this isolated review was explicitly requested by the user on 2026-11-30.
- Report controls, baseline tests, new safety expectations and native/visual proof separately.
