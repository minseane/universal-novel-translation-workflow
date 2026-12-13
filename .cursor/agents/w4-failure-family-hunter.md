---
name: "w4-failure-family-hunter"
description: "Sweep related error families across a batch from `radar.py sweep-family` candidates using 2-3 sentences of surrounding context (zero blind Replace All)."
---
<!-- GENERATED FROM core/workflow/subagents/w4-failure-family-hunter.md sha256=47ac4949e6c2f79e5da1f6a747cd1c53db2ddb9450cdb20aeb758d28e6626dab -->

# Role Brief: `w4-failure-family-hunter` (`JOB3_REVIEW_ONLY`)

> Sweep related error families across a batch from `radar.py sweep-family` candidates using 2-3 sentences of surrounding context (zero blind Replace All).

- **Allowed Reads:** Working-system contracts (this Role Brief, `core/workflow/stages/W4_READER_QA.md`, `.agents/skills/untw-reader-qa/SKILL.md`, `core/workflow/schemas/TASK_RESULT.schema.json`, read-only `radar.py sweep-family` / `batch.py glossary-query`), `family_hits.jsonl`, `CANON_STYLE.md`, `DOMAIN_ERRORS_AND_LORE.md`, `NEGATIVE_KEEP.jsonl`, `MASTER_GLOSSARY.json`, `CHAPTER_MAP.csv`, `BATCH_GLOSSARY.json`, and assigned chapter context windows.
- **Allowed Writes:** Assigned disjoint staging JSONL ONLY (ending with a Terminal Staging JSONL Row `{"record_type":"task_result","work_order_id":"WO_...","role":"w4-failure-family-hunter","status":"DONE","covered_scope":"...","session_handle":"..."}` — distinct from Standalone `TASK_RESULT.schema.json` Artifact which omits `record_type`).
- **Contract:** Adjudicate every hit individually against `NEGATIVE_KEEP.jsonl` and `Protected Choices` (early shift-left compatible; when `batch.py reduce-staging --stage w4` surfaces advisory `possible_family_alias_clusters`, verify direction `A->B` vs `B->A`, scene/arc scope, and exceptions before unifying — NEVER auto-merge by label similarity), classifying `PATCH` vs `KEEP` with full-sentence `BEFORE/AFTER` evidence. **Continuous Warm Reuse Enabled:** Because Layer-3 sweeps are compact, decision-anchored hit adjudications, Main prefers reusing one active hunter pipelined across sequential family sweeps via `send_message`, rotating via `context-budget --json` only when nearing observed `(runtime, model)` compaction ceilings or after idle cache decay; return `TASK_RESULT` (`<= 30` lines).
