---
name: untw-file-integrity
description: Enforce UNTW JOB4_FILE_OPS guarded writes, cross-OS locks, WAL recovery, E_reverts_fix, POSTED protection, /compare, /save-edits, /wiki, and W5 EPUB 3 / multi-format exports.
license: AGPL-3.0-only
---

# `untw-file-integrity`

Follow `core/workflow/stages/W5_CORRECTION_EXPORT.md` and `.agents/rules/untw-safety-invariants.md`:
1. Route all canonical mutations through `guarded_patch.py` (`apply-reader`, `sync-manual-edit`, `commit-deltas`, `rollback`) and `batch.py mark-posted` under stable `.novel.lock` + WAL recovery.
2. Enforce `E_reverts_fix`, `NEGATIVE_KEEP.jsonl`, `ceo_lock`, `POSTED` byte-slice SHA-256 preservation, and Level-3 `freeze-exports` (`FROZEN_EXPORT_IMMUTABLE`).
3. Support on-demand `/compare` (`batch.py diff-view`), `/save-edits` (`guarded_patch.py sync-manual-edit`), and spoiler-free `/wiki` (`export.py glossary-export`, fail-closed on null `first_use`).
4. Verify EPUB 3 export gate and truthful `verification_level` (`SEMANTIC_VERIFIED` vs `SPOT_CHECKED`) in `export_receipt.json`.
