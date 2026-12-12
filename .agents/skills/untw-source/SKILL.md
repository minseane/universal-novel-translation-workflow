---
name: untw-source
description: Handle UNTW /new onboarding, Step 0 triage, /clean-source 2-phase hygiene, and W1 source integrity (probe-source, convert-source, clean-source, start, check-source, bridge-guard).
license: AGPL-3.0-only
---

# `untw-source`

Follow `core/workflow/stages/NEW.md`, `core/workflow/stages/CLEAN_SOURCE.md`, and `core/workflow/stages/W1_SOURCE.md`:
1. Always run Step 0 Triage (`batch.py --json init-novel --novel <id> --check-only`) before writing files; forbid overwriting existing novels (`EXISTING_NOVEL_DISPATCH`). Use `scan-adoption-inputs` + `commit-deltas --stage-context new-adoption` when onboarding existing legacy translations.
2. Discover `4/16/7` 3D presets or custom user overrides via `preset-list` / `preset-scaffold --scope user`, freeze once at `/new` (`Source > user choice > preset`, zero live-link), keep `MASTER_GLOSSARY.json#terms = []`, and support `init-preset-snapshot` for legacy pre-`v1.1.0` novels.
3. Stop immediately on PUA font obfuscation (`PUA_OBFUSCATION_DETECTED`, exit `3`), `> 3%` retention drop (`RETENTION_DROP_EXCEEDED`), `DUPLICATE_CHAPTER_HEADING`, or unresolved `TITLE_ONLY_GATE` / `BODY_MISSING`.
4. Never mutate `SOURCE/ORIGINAL/`, `SOURCE/WITNESSES/`, or chapters `<= max_posted_ch`; enforce `F14` path containment across internal vs external user-authorized inputs, and check `untw.py context-budget --json` (`Warm Reuse | Handoff + Rotate`) before reusing `w1-source-auditor` across heavy source slices.

**Optional Hako retrieval.** Only on request, preview the authorized series with `--plan` and choose volumes, a range or individual chapters. Keep the saved crawl separate from canonical source files. Reuse the matching crawl directory for resume, `--update` or offline `--rebuild`. Treat `--for-adoption` output as a candidate mapping. Verify IDs and chapter coverage before adoption. Respect access denials and stop on rate limits.
