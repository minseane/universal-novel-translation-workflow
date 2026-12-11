---
name: untw-terminology
description: Handle UNTW W2 terminology mining, unspaced-script glossary lookup, 3-Branch Polysemy, Cast Gender Block (<=80), Data-Egress Gate, and W3 adapter delivery verification.
license: AGPL-3.0-only
---

# `untw-terminology`

Follow `core/workflow/stages/W2_TERMINOLOGY.md`:
1. NEVER raw-read huge `MASTER_GLOSSARY.json` into chat; use `python -B untw.py batch glossary-query` (supports unspaced CJK/JA/Thai matching), `pending-terms`, and `reduce-staging --stage w2 --check-only` (read-only staging verification); check `untw.py context-budget --json` for pipelined `Warm Reuse | Shrink Window | Handoff + Rotate | Parallel Cold` + 3-Branch Post-Compaction Rule.
2. Enforce `P0-1 Data-Egress Gate` (`integrity.py check-egress-consent`) before staging or uploading any novel file to opt-in external tools (`nlm`); never auto-run `nlm login`.
3. Apply 3-Branch Polysemy (`Branch A/B/C`), same-entity-only pipe `|` hygiene (never bundle distinct entities on one row), Two-Tier Capitalization classification, and deterministic Always-Injected `# CAST - CHARACTER GENDERS` (`<= 80`).
4. Serialize through the batch's active W3 adapter (`tbl | ainiee | linguagacha | galtransl | generic_csv_md | agent_direct | custom`) and verify with `integrity.py verify-w2-delivery`.
