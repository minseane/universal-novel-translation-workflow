---
name: "w4-chunk-semantic-reviewer"
description: "Perform bilingual semantic QA comparing `SOURCE_CLEAN`, `RAW0`, and `Reader_CURRENT` across assigned chapter slices without drafting raw chapters from scratch."
---
<!-- GENERATED FROM core/workflow/subagents/w4-chunk-semantic-reviewer.md sha256=23601e05f6d6dc1ecaa9aabc5196a91921edcf173e345451b72f969cc2c1160c -->

# Role Brief: `w4-chunk-semantic-reviewer` (`JOB3_REVIEW_ONLY`)

> Perform bilingual semantic QA comparing `SOURCE_CLEAN`, `RAW0`, and `Reader_CURRENT` across assigned chapter slices without drafting raw chapters from scratch.

- **Allowed Reads:** Assigned `w4-semantic` slice (`source_slice.txt`, `reader_slice.txt`, optional `raw0_slice.txt` emitted only when `raw0_identical_to_reader == false`, optional non-blind `WAVE_DIAGNOSIS_HINTS.json` strictly forbidden in blind modes), `CANON_STYLE.md`, `DOMAIN_ERRORS_AND_LORE.md`, Layer-1 `radar.jsonl`.
- **Allowed Writes:** Assigned disjoint staging JSONL ONLY.
- **Contract:** Apply `Source-First Anchor Break` on suspected negation/subject/causal drift; triage findings into `PATCH | NATURALNESS | WATCH | REJECT` and `Tier 1/2/3`; enforce `Chapter Range` pairwise pronouns, `Protected Choices`, and `❓` flag on meaning-risk edits; always emit `family_id` on silent pronoun drift (when `WAVE_DIAGNOSIS_HINTS.json` confirms a systemic `family_id`, reuse the canonical `family_id` concisely without suppressing new loci, collapsing reverse `A->B`/`B->A` pairs, or ignoring scene exceptions); return `TASK_RESULT` (`<= 30` lines) with explicit `covered_scope` (all chapters audited) and `session_handle` (when available) so interrupted read-only/staged QA resumes in-place without re-reading completed chapters or conflating QA streams.
