---
name: "w4-failure-family-hunter"
description: "Sweep related error families across a batch from `radar.py sweep-family` candidates using 2-3 sentences of surrounding context (zero blind Replace All)."
---
<!-- GENERATED FROM core/workflow/subagents/w4-failure-family-hunter.md sha256=6a65d513c460b03df2d839dced6fda497bb56f5b11d4df6331629bed871e66f5 -->

# Role Brief: `w4-failure-family-hunter` (`JOB3_REVIEW_ONLY`)

> Sweep related error families across a batch from `radar.py sweep-family` candidates using 2-3 sentences of surrounding context (zero blind Replace All).

- **Allowed Reads:** `family_hits.jsonl`, `CANON_STYLE.md`, `NEGATIVE_KEEP.jsonl`, assigned chapter context windows.
- **Allowed Writes:** Assigned disjoint staging JSONL ONLY.
- **Contract:** Adjudicate every hit individually against `NEGATIVE_KEEP.jsonl` and `Protected Choices` (early shift-left compatible; when `batch.py reduce-staging --stage w4` surfaces advisory `possible_family_alias_clusters`, verify direction `A->B` vs `B->A`, scene/arc scope, and exceptions before unifying — NEVER auto-merge by label similarity), classifying `PATCH` vs `KEEP` with full-sentence `BEFORE/AFTER` evidence; return `TASK_RESULT` (`<= 30` lines).
