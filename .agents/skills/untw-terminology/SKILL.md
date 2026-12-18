---
name: untw-terminology
description: Handle UNTW W2 context-first terminology mining, unspaced-script glossary lookup, 3-Branch Polysemy, Cast Gender Block, Data-Egress Gate, and W3 adapter delivery projection and verification.
license: AGPL-3.0-only
---

# `untw-terminology`

Follow `core/workflow/stages/W2_TERMINOLOGY.md` and `core/workflow/subagents/w2-glossary-miner.md`:

1. **Read Full Range & Never Raw-Read Huge Files:** Read 100% of `W1`-locked chapters including titles and zero-hit sentences. NEVER raw-read a large `MASTER_GLOSSARY.json` into chat; use `batch slice-window --mode w2-source --chapters ... --out-dir ...` (produces `window.json`), `batch glossary-query` (unspaced CJK/JA/Thai matching), and `batch pending-terms`.
2. **Research First, Normalize Second:** Apply 3-Branch Polysemy (`Branch A/B/C`), same-entity-only pipe `|` hygiene, directed address tracking (`A -> B` ≠ `B -> A`), IP/canon verification, `profanity_policy` projection, and real-character `# CAST - CHARACTER GENDERS` (no phantom substrings, no dropping speaking characters). For returning speakers even without new terms, compare S01 and a comparable same-edition scene. After each wave Main merges address, narrative reference and milestones into **Relationships and narrative reference** in the W2 proposal draft on disk. Resume there. Show the three W2 columns only for new, unsupported or changed pairings. Use a targeted fresh independent check only when competing evidence-backed readings remain after self-check.
3. Consolidate findings by meaning and referent. Explain real choices in context. Apply approved terms and inspect actual app or Direct inputs.
4. **Project, Inspect & Respect Egress Gate:** For Lane A external apps (`tbl`, `ainiee`, `linguagacha`, `galtransl`, `generic_csv_md`, `custom`), build packages via `integrity project-w2-delivery --out-dir DIR [--style-file F]` and verify via `integrity verify-w2-delivery --out-dir DIR [--w2-decisions F] [--out-zip ...]`. For same-workspace Lane B Direct, use local source, brief, and live knowledge directly (no `lane_b_contract.json` or dummy source copies). Always inspect emitted translator output on initial delivery, edits, or lane switches. Obtain authorization for the exact service, material and action before any optional external upload (`nlm`); never auto-run `nlm login`.
