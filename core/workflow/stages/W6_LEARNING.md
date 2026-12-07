# Stage `W6` — Post-Close Learning, Controlled Self-Pruning & Tier-3 Evolution

## P0-3 Execution Preconditions
- **Post-Close Boundary:** Global W6 promotion runs **strictly after `batch.py close`** (when `ACTIVE_BATCHES.json` has zero `in_progress` batches for the novel) and after explicitly acknowledging all `target_stage: "W6"` entries in `WORKFLOW_FEEDBACK_QUEUE.jsonl` (`DONE | DEFERRED | NO_PROMOTION`).
- **`NO_PROMOTION` Fast Path:** For isolated one-off typos, record `NO_PROMOTION` (`guarded_patch.py commit-deltas --stage-context w6 --no-promotion`) resulting in `0` mutations across Tier-2 and Tier-3 files.

## Controlled Self-Pruning & `> 100` Rollover
- Classify recurring Tier-2 lessons/terms with explicit actions **`KEEP | MERGE | REPLACE | RETIRE`** (No-Loss discipline). Hard-locked items (`ceo_lock`, `NEGATIVE_KEEP.jsonl`, `POSTED` rows) can NEVER be silently retired or downgraded.
- Run `guarded_patch.py compact-history --novel <id> [--apply]` to strip old snapshot bloat and enforce WAL-atomic `PENDING`/`DEFERRED`-safe `> 100` rollover on 11-column `ISSUES_AND_LESSONS.csv` (`history/ISSUES_AND_LESSONS_ARCHIVE.csv`) and Union-Find connected-component rollover on `WORKFLOW_FEEDBACK_QUEUE.jsonl`.

## Tier-3 Core Self-Evolution Quiescence & Anti-Regression Gate
1. **Global Quiescence:** `integrity.py system-stage` and `system-apply` require `ACTIVE_BATCHES.json == []` across **ALL** novels, valid `SYSTEM_VERSIONS.json` SHA parity, and `.system.lock` with zero live helper leases.
2. **Protected Evaluators & Code Boundary:** `MUTABLE` `.md` docs/presets may stage directly as `STAGED_MUTABLE_DOC`. Any patch touching `.py`, `*.schema.json`, `.agents/rules/untw-safety-invariants.md`, `tools/lint_harness.py`, or `core/workflow/tests/*` MUST stop at **`QUEUED_FOR_HUMAN_REVIEW`** and requires an explicit `--human-review-receipt`.
3. **Positive & Unseen-Case Anti-Regression Check:** Before applying any Tier-3 rule change, verify it preserves existing `POSITIVE_PATTERN` cases and handles at least one unseen edge case without weakening locked evaluators.
