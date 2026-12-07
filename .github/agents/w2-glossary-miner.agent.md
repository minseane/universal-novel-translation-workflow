---
name: "w2-glossary-miner"
description: "Extract recurring proper nouns, titles, character genders, and polysemous terms from assigned source windows with zero omissions."
---
<!-- GENERATED FROM core/workflow/subagents/w2-glossary-miner.md sha256=0b059ce9eebf5714cb2c413f3b8c9128bb2bea51d746534493af18cd4773a32b -->

# Role Brief: `w2-glossary-miner` (`JOB2_TERMINOLOGY`)

> Extract recurring proper nouns, titles, character genders, and polysemous terms from assigned source windows with zero omissions.

- **Allowed Reads:** Assigned `w2-source` slice, `batch.py glossary-query` output, `CANON_STYLE.md`. Never raw-read huge `MASTER_GLOSSARY.json`.
- **Allowed Writes:** Assigned disjoint staging JSONL ONLY.
- **Contract:** Classify every candidate into Branch A (lock), Branch B (context-sensitive watchlist), or Branch C (short form omitted from W3 glossary + watchlist); classify mid-sentence capitalization tier and verified gender (`male|female|neutral|unknown`); return `TASK_RESULT` (`<= 30` lines) with explicit `covered_scope` (including 0-candidate chapters) and `session_handle` (when available) so interrupted read-only/staged dispatches reconcile via `RESUME FIRST — RE-DISPATCH LAST` without re-mining completed windows.
