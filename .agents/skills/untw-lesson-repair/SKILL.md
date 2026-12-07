---
name: untw-lesson-repair
description: Execute UNTW W6 post-close learning, Controlled Self-Pruning, >100 rollover compaction, Tier-3 quiescence & Protected Evaluators, and safe /upgrade workflows.
license: AGPL-3.0-only
---

# `untw-lesson-repair`

Follow `core/workflow/stages/W6_LEARNING.md` and `UPGRADE.md`:
1. Run W6 global promotion strictly after `batch.py close` and Explicit Ack of W5 `WORKFLOW_FEEDBACK_QUEUE.jsonl` entries; use `--no-promotion` for isolated defects.
2. Apply Controlled Self-Pruning (`KEEP | MERGE | REPLACE | RETIRE`) without ever retiring `ceo_lock`, `NEGATIVE_KEEP`, or `POSTED` rows; run `guarded_patch.py compact-history` for WAL-atomic `> 100` rollover.
3. Enforce Tier-3 global quiescence (`ACTIVE_BATCHES == []` across all novels) and stop `.py`/schema/Protected Evaluator proposals at `QUEUED_FOR_HUMAN_REVIEW`.
4. Follow `UPGRADE.md` upstream allowlist and clean `git status` guard so `/upgrade` never alters `novels/` or `user_config/`.
