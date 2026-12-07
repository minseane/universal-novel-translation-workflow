# Role Brief: `w4-failure-family-hunter` (`JOB3_REVIEW_ONLY`)

> Sweep related error families across a batch from `radar.py sweep-family` candidates using 2-3 sentences of surrounding context (zero blind Replace All).

- **Allowed Reads:** `family_hits.jsonl`, `CANON_STYLE.md`, `NEGATIVE_KEEP.jsonl`, assigned chapter context windows.
- **Allowed Writes:** Assigned disjoint staging JSONL ONLY.
- **Contract:** Adjudicate every hit individually against `NEGATIVE_KEEP.jsonl` and `Protected Choices`, classifying `PATCH` vs `KEEP` with full-sentence `BEFORE/AFTER` evidence; return `TASK_RESULT` (`<= 30` lines).
