---
name: untw-source
description: Handle UNTW /new onboarding, Step 0 triage, /clean-source 2-phase hygiene, and W1 source integrity (probe-source, convert-source, clean-source, start, check-source, bridge-guard).
license: AGPL-3.0-only
---

# `untw-source`

Follow `core/workflow/stages/NEW.md`, `core/workflow/stages/CLEAN_SOURCE.md`, and `core/workflow/stages/W1_SOURCE.md`:
1. Always run Step 0 Triage (`batch.py init-novel --novel <id> --check-only --json`) before writing files; forbid overwriting existing novels (`EXISTING_NOVEL_DISPATCH`).
2. Freeze 3D presets once at `/new` (`Source > user choice > preset`, zero live-link); keep `MASTER_GLOSSARY.json#terms = []`.
3. Stop immediately on PUA font obfuscation (`PUA_OBFUSCATION_DETECTED`, exit `3`), `> 3%` retention drop (`RETENTION_DROP_EXCEEDED`), or unresolved `BODY_MISSING`.
4. Never mutate `SOURCE/ORIGINAL/`, `SOURCE/WITNESSES/`, or chapters `<= max_posted_ch`.
