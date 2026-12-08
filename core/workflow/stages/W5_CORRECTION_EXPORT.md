# Stage `W5` — Correction, 3-Tier Maintenance, Utilities & Export (`JOB4_FILE_OPS`)

## Entry Check & Three On-Demand Utilities
- **Unsynced Manual Edit Check:** At W5 start, if `Reader_CURRENT.txt` SHA on disk differs from `BATCH_STATE.json#reader_current_sha`, ask 1 concise question and run `/save-edits` (`guarded_patch.py sync-manual-edit`) before exporting.
- **Three Optional Utilities (`0` overhead unless invoked):**
  1. **`/compare <chapters>` (`batch.py diff-view --layout stacked|html|table`):** Default `stacked` omits `RAW0` when identical to `Reader`; `html` writes a self-contained 2-column HTML diff with strict `html.escape()`.
  2. **`/save-edits` (`guarded_patch.py sync-manual-edit`):** Diffs manual disk edits against committed baseline, fails closed on `POSTED` changes or altered headings, and locks edited lines under `actor: "user_manual_edit"` (`E_reverts_fix`) without polluting `NEGATIVE_KEEP.jsonl`.
  3. **`/wiki [up_to_chapter]` (`export.py glossary-export --up-to-chapter <N> [--include-legacy-unnumbered] --format md|txt`):** Exports public allowlist (`source, target, category, summary, first_use`) strictly up to chapter `N` (with explicit opt-in `--include-legacy-unnumbered` for legacy terms), stripping internal remarks and failing closed (`AMBIGUOUS_FIRST_USE`) if any active term lacks a valid integer `first_use`.

## Three-Tier Post-Export Maintenance & Export Gates
1. **Level 1 (`micro_fix`):** Surgical single-span fix via `guarded_patch.py apply-reader` + re-export.
2. **Level 2 (`batch_patch`):** Related-family sweep inside current batch + re-export.
3. **Level 3 (`canon_revision`):** Freeze all prior verified exports first (`export.py freeze-exports` or `--maintenance-tier canon_revision`, blocking overwrites with `FROZEN_EXPORT_IMMUTABLE`), present impact delta table + `grilling`, then emit a new sibling export directory.
- **Multi-Format Export (`export.py w5-export`):** Verifies full `POSTED` `chapter_byte_sha256` preservation FIRST, then filters `chapters_hold` out of `FULL_Reader.txt` / `FULL_Reader.md` / `FULL_Reader.epub` (stamping `excluded_hold_chapters` and `reader_current_sha` in `export_receipt.json`) and writes publish output (`plain_txt`, `markdown`, validated **RTL/LTR EPUB 3** with `mimetype`/`nav.xhtml`/`toc.ncx`/dark-mode-safe `style.css` + Unicode TOC, or declarative JSON `custom` template), plus honest `verification_level: "SEMANTIC_VERIFIED" | "SPOT_CHECKED"` and `audited_chapters`.
- **Post-Export:** Record published chapters via `batch.py mark-posted`. If `USER_PREFERENCES.guidance_level == "beginner"` and `level_nudge_shown == false`, offer one gentle `/level` upgrade hint after the first completed batch and mark `level_nudge_shown = true`. Supports `fast_publish_after_w4` (skipping W6 cleanly when chosen).
