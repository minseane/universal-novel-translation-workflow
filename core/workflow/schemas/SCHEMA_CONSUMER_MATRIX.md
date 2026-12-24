# Project data and consumers

Maintenance reference. Runtime tasks start in AGENTS.md.

| Data | Write | Read |
|---|---|---|
| NOVEL_PROFILE | NEW and authorized profile edits | Parsers, adapters, styles and export |
| CHAPTER_MAP | W1 check-source --build-map | Edition, logical numbering, verified heading-only chapters and historical references |
| BATCH_STATE v1/2/3 | Start, source check, delivery, Direct, intake and review | Resume and handoff. Only Master v1 uses batch watch decisions, with absence distinct from an explicit empty list. Preserve per-batch snapshots and issued packets. |
| MASTER_GLOSSARY v1 | Existing novel data | Historical decisions and W5. Read schema version before defaults. |
| MASTER_GLOSSARY v2 | NEW, batch migrate-novel, patch term | W2, glossary-query, adapters, verify, W3, windows, radar, QA, W5 and W6. Check edition and actual chapters before matching. Preserve scoped usage_note, voice and locked decisions. |
| CAST_RELATIONS v1 with Master v2 | NEW, batch migrate-novel, patch relation | Protected Tier-2 novel data. Verify owner ID, direction, time bounds and conditions for W2, either lane, semantic, hunter, QA and W6. Native receives target prose only. Missing CAST blocks v2 writes. The empty template belongs to Core. |
| BATCH_GLOSSARY | Adapter projection | Flat app mappings only |
| NEGATIVE_KEEP | Project notes | Scene-level advice |
| CANON_STYLE, DOMAIN_ERRORS_AND_LORE | NEW, migration and authorized project edits | Narration, protected choices and examples. Reference Master and CAST IDs in lore. |
| Reader_CURRENT | W4 acceptance and W5 | Current editions, lookup, export and publication preview |
| SYSTEM_VERSIONS | Core maintenance | Upgrade and hydration |
