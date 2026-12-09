# Stage `/clean-source` — Two-Phase Core Source Hygiene Engine

Runs as an independent pre-W1 hygiene pass over raw source files without invoking LLMs to rewrite original prose.

## Mandatory Two-Phase Flow (`--dry-run` -> User Confirm -> `--apply`)
1. **Phase 1 (`--dry-run`):** Run `python -B untw.py batch --json clean-source --novel <id> --source <file> --dry-run`.
   - Uses frozen `NOVEL_PROFILE.json#effective_config.hygiene_patterns` (never live-linked to upstream presets).
   - Runs statistical line-frequency watermark detection, duplicate-chapter hash detection, `starts_with_heading` guard protecting 2-in-1 chapters (`二合一`), and `per_chapter_retention_check` (`> 3%` non-whitelist drop halts fail-closed with exit `3`).
2. **Phase 2 (`--apply --plan-sha <64-hex>`):** Pass the exact `plan_sha256` from the approved `--dry-run` preview (`removed_preview`, `source_sha256`) to write cleaned output strictly under `novels/<id>/SOURCE/CORRECTED/`. Watermark detection counts and strips boundary lines (`[:3]`/`[-5:]`) only — interior prose lines are preserved.
   - **Immutable Originals:** `SOURCE/ORIGINAL/` and `SOURCE/WITNESSES/` are NEVER modified.
   - **Incremental Re-Clean Guard:** Refuses to clean or renumber chapters `<= max_posted_ch` (exit `5`).
