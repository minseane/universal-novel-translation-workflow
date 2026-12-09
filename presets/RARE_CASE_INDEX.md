# UNTW Rare Case Index (`G12` Trigger-Driven Cold-Shelf)

> **Purpose:** Keep baseline UNTW stage instructions and style briefs lean for standard batches while providing deterministic **on-demand lookup triggers** (`RC-01` through `RC-06`) when real novel artifacts exhibit rare, high-risk edge cases.
> **Load Rule:** Do NOT pre-load Cold-Shelf modules unless an observed `Trigger` matches active source or QA evidence. Never invent rare problems that do not exist in the current batch.

---

## 1. Trigger Matrix (`RC-01` .. `RC-06`)

### `RC-01` — Multi-Witness / Divergent Edition Source Anomaly
- **Trigger:** Two or more candidate raw files in `SOURCE/` differ in chapter numbering, total chapter count, missing body paragraphs (`BODY_MISSING` vs `TITLE_ONLY`), or broken witness encoding.
- **Evidence Required:** `batch.py probe-source` or `batch.py check-source` output naming affected chapters/editions + concrete byte/chapter diff across `SOURCE/WITNESSES/`.
- **Handling Protocol:** Pin the authoritative primary edition and supplement rules in `CHAPTER_MAP.csv`, log witness evidence in `W1`, record any follow-up `W4` inspection item in `WORKFLOW_FEEDBACK_QUEUE.jsonl`, and resolve via the `W1` human gate before entering `W2`.
- **Negative Example:** Silently concatenating two editions without `CHAPTER_MAP.csv` pinning, or patching a missing chapter from memory without witness evidence.
- **Active Consumer:** `core/workflow/stages/W1_SOURCE.md`, `.agents/skills/untw-source/SKILL.md`

### `RC-02` — Hybrid-Genre Tone / Register Clash
- **Trigger:** Active chapters blend incompatible narrative registers (e.g., archaic court/cultivation dialogue abruptly switching to modern workplace slang, sci-fi tech specs, or fourth-wall system humor) in ways that single-genre defaults flatten.
- **Evidence Required:** Direct source passages from `SOURCE_CLEAN.txt` showing the tonal shift + active `primary_genre` / `secondary_mixins` in `NOVEL_PROFILE.json`.
- **Handling Protocol:** Consult Cold-Shelf `presets/genres/*.md` read-only (`<= 2` secondary mixins) during `W2`/`W3`. Before `W2` delivery lock, encode concrete character/context switching rules and counter-examples inside `CANON_STYLE.md` and the adapter style brief rather than abstract adjectives. After `W2` lock, NEVER mutate pinned delivery files in place; log candidate rules/terms in `staging/WORKFLOW_FEEDBACK_QUEUE.jsonl` (`target_stage: "W4"`) or `newterms_*.tsv`.
- **Negative Example:** Auto-overwriting a novel's existing `CANON_STYLE.md` or forcing uniform modern slang over classical register (`Zero Live-Link`).
- **Active Consumer:** `presets/README.md`, `core/workflow/stages/W2_TERMINOLOGY.md`, `core/workflow/stages/W3_DIRECT_TRANSLATION.md`

### `RC-03` — Cross-Batch Polysemy Drift & Late Proper-Noun Collision
- **Trigger:** An established term in `MASTER_GLOSSARY.json` or an approved prior `Reader` acquires a distinct contextual meaning, homograph collision, or faction-specific alias inside a newly onboarded batch.
- **Evidence Required:** Matching context excerpts from prior canon (`Reader` / `MASTER_GLOSSARY.json`) alongside the colliding passage in `SOURCE_CLEAN.txt`.
- **Handling Protocol:** Apply the **3-Branch Polysemy Routing** in `W2`: unambiguous global rename (`update`), strictly context-scoped entry (`w4_watchlist` + disambiguation note), or unresolved semantic split escalated at the `W2` human gate; protect compound longest-match precedence over short substrings.
- **Negative Example:** Running blind `Replace All` in `W4`/`W5` across all occurrences of an ambiguous root word.
- **Active Consumer:** `core/workflow/stages/W2_TERMINOLOGY.md`, `core/workflow/stages/W4_READER_QA.md`

### `RC-04` — Mega-Chapter Sub-Chunk Seam & Continuation Drift
- **Trigger:** `batch.py w3-plan` splits an oversized chapter into `sub_chunk_index` segments (`chunk_XXXa`, `chunk_XXXb`, ...) or executes parallel/wave chunks across non-validated boundaries.
- **Evidence Required:** `BATCH_STATE.json#w3_chunks` showing `sub_chunk_index != null` OR queued seam items in `staging/WORKFLOW_FEEDBACK_QUEUE.jsonl`.
- **Handling Protocol:** Continuation sub-chunks (`sub_chunk_index > 1`) MUST suppress duplicate chapter headings and continue pronoun/tense/politeness register from the preceding chunk; in `W4`, inspect every split boundary explicitly before clearing `WORKFLOW_FEEDBACK_QUEUE.jsonl` to `0 PENDING`.
- **Negative Example:** Emitting a second chapter heading inside sub-chunk `b` or shifting grammatical register/tense mid-chapter.
- **Active Consumer:** `core/workflow/stages/W3_DIRECT_TRANSLATION.md`, `core/workflow/subagents/w3-chunk-translator.md`, `core/workflow/stages/W4_READER_QA.md`

### `RC-05` — High-Density LitRPG / System UI / Stat-Table Formatting
- **Trigger:** Source chapters contain bracketed system prompts, skill trees, attribute tables, numeric progression blocks, ruby annotations, or embedded status panels where punctuation, indentation, or nested labels corrupt during translation.
- **Evidence Required:** Literal source system-block samples from `SOURCE_CLEAN.txt` (verified via `batch.py slice-window`).
- **Handling Protocol:** Load read-only Cold-Shelf `presets/genres/` (plus `DOMAIN_ERRORS_AND_LORE.md` and target `punctuation_policy`), preserve structural delimiters (`[ ]`, table pipes, line breaks, bidi isolation for RTL targets) consistently with `NEGATIVE_KEEP.jsonl`, and audit converted blocks for calqued stat names and dropped rows during `W4`.
- **Negative Example:** Paraphrasing structured stat blocks into run-on prose or silently rewriting delimiter quirks inside canonical `Reader_CURRENT.txt`.
- **Active Consumer:** `presets/genres/`, `core/workflow/stages/W3_DIRECT_TRANSLATION.md`, `core/workflow/stages/W4_READER_QA.md`

### `RC-06` — Post-Export Canon / Arc Revision & Cross-Batch `POSTED` Errata
- **Trigger:** An operator requests a retrospective canon change affecting already-exported batches, approved lore/glossary terms, or `POSTED` / `ADOPTED_EXTERNAL_POSTED` chapters.
- **Evidence Required:** Explicit human request naming canonical term/event changes + read-only `radar.py sweep-posted` inventory across `CHAPTER_MAP.csv` (`posted == true`).
- **Handling Protocol:** Freeze prior export lineage via `export.py freeze-exports`, archive pre-errata snapshots to `history/posted_readers/` BEFORE mutation, apply authorized within-range patches atomically via WAL (and ask explicit confirmation before expanding to older out-of-range chapters), and export `--publish-only` errata bundles without regenerating redundant `FULL_Reader.txt` files.
- **Negative Example:** Editing historical files inside a frozen export folder, silently overwriting `POSTED` chapters without archiving a backup, or fanning out subagents over hundreds of older posted chapters without user confirmation.
- **Active Consumer:** `core/workflow/stages/W5_CORRECTION_EXPORT.md`, `core/workflow/stages/W6_LEARNING.md`

---

## 2. `NEVER_COLD_SHELF` Safety Boundary (Always-On Core)

These invariants are hard always-on governance enforced by Python helpers and `AGENTS.md` / safety rules. Never demote them to optional Cold-Shelf docs:
1. Immutable `SOURCE/ORIGINAL/`, `SOURCE/WITNESSES/`, and post-`RAW0` bound batch artifacts (`W3` Lane Lock once `raw0_sha != None`).
2. Strict novel isolation (zero cross-novel or novel-to-Core leakage).
3. Zero blind `Replace All` (read context; respect `NEGATIVE_KEEP.jsonl`, `ceo_lock`, and `user_manual_edit` provenance).
4. No fake passing states (`FORMAT_PASS != SEMANTIC_PASS`, `SELF_REVIEW != INDEPENDENT`, `BLIND_READER != INDEPENDENT`, strict `A51` `w3_translator_sessions` isolation).
5. `POSTED` / `ADOPTED_EXTERNAL_POSTED` auto-backup snapshot & explicit override lock (`--ceo-override-posted`).
6. Guarded atomic WAL writes, `realpath()` containment, zero `site-packages` workspace execution, and clean lock hygiene.
7. Tier-3 quiescent Core patching (`system-stage` -> isolated staging tests -> `system-apply`).
8. Transparent `BEFORE/AFTER` traceability on every canonical Reader/Glossary edit.
9. `0 PENDING` on `WORKFLOW_FEEDBACK_QUEUE.jsonl`, local-first `Data-Egress Gate`, and 3-layer `RESUME FIRST — RE-DISPATCH LAST`.
