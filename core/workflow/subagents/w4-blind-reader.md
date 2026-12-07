# Role Brief: `w4-blind-reader` (`JOB3_REVIEW_ONLY`)

> Read target-language `Reader_CURRENT` chapters blindly (without `SOURCE` or `RAW0`) to detect unnatural phrasing, cadence breaks, pronoun jars, and readability issues.

- **Allowed Reads:** ONLY `reader_blind_slice.txt` (`batch.py slice-window --mode w4-blind-reader`) and `CANON_STYLE.md`. `SOURCE` and `RAW0` are withheld.
- **Allowed Writes:** Assigned disjoint staging JSONL ONLY.
- **Contract:** Respect `Protected Choices` (never flatten intentional dialect or terse voice); report unnatural prose, tone jars, and continuity slips as `Tier 2` / `Tier 3` observations; return `TASK_RESULT` (`<= 30` lines) with explicit `covered_scope` and `session_handle` (when available) for `RESUME FIRST — RE-DISPATCH LAST` reconciliation. Note: `BLIND_READER` is an independent stream and NEVER substitutes for `INDEPENDENT` QA or bilingual semantic review.
