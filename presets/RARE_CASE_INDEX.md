# UNTW Rare Case Index (`G12` Trigger-Driven Cold-Shelf)

> **Purpose:** Keep baseline UNTW stage contracts and style briefs lean for routine batches while providing deterministic **on-demand lookup triggers** (`RC-01` through `RC-06`) when real novel artifacts exhibit rare, high-risk edge cases.
> **Load Rule:** Do NOT pre-load Cold-Shelf modules unless an observed `Trigger` matches active source, translation, or QA evidence. Never invent rare problems that do not exist in the current batch.

---

## 1. Trigger Matrix (`RC-01` .. `RC-06`)

### `RC-01` — Multi-Witness / Divergent Edition Source Anomaly
- **Trigger:** Two or more candidate raw files in `SOURCE/` differ in chapter numbering, total chapter count, missing body paragraphs (`BODY_MISSING` vs genuine `TITLE_ONLY`), OCR fidelity, or encoding.
- **Evidence Required:** `batch probe-source` or `batch check-source` findings naming affected chapters/editions plus concrete text/chapter diffs across `SOURCE/WITNESSES/`.
- **Method.** Compare the primary edition with a witness only at disputed passages. Keep each edition separate and continue from the last aligned event.
- **Negative Example:** Silently concatenating two editions without pinning provenance, or patching a missing chapter from memory without witness text.
- **Active Consumer:** `core/workflow/stages/W1_SOURCE.md`

### `RC-02` — Hybrid-Genre Tone / Register Clash
- **Trigger:** Active chapters blend sharply contrasting narrative registers (e.g., archaic cultivation/Murim court speech colliding with modern workplace slang, sci-fi technical logs, or fourth-wall system humor) that single-genre defaults flatten.
- **Evidence Required:** Direct source passages from `SOURCE_CLEAN.txt` demonstrating the tonal shift plus active `primary_genre` / `secondary_mixins` (`<= 2`) in `NOVEL_PROFILE.json`.
- **Method.** Open the relevant genre preset for unfamiliar conventions and verify them against the actual scene. Save exceptions in this novel only.
- **Negative Example:** Auto-overwriting a novel's existing `CANON_STYLE.md` or forcing uniform modern slang across classical dialogue (`Zero Live-Link`).
- **Active Consumer:** `presets/README.md`, `core/workflow/stages/W2_TERMINOLOGY.md`, `core/workflow/stages/W3_DIRECT_TRANSLATION.md`

### `RC-03` — Cross-Batch Polysemy Drift & Late Proper-Noun Collision
- **Trigger:** An established term in `MASTER_GLOSSARY.json` or an approved prior `Reader` acquires a distinct contextual meaning, homograph collision, or faction-specific alias in a new batch.
- **Evidence Required:** Matching context excerpts from prior canon (`Reader` / `MASTER_GLOSSARY.json`) alongside the colliding passage in `SOURCE_CLEAN.txt`.
- **Handling Protocol:** Compare prior and new scenes separately and resolve under `core/workflow/stages/W2_TERMINOLOGY.md`: keep unambiguous entity renames (`adjust_master` preserving `canonical_id`) distinct from genuine multi-sense entries (`senses[]` plus distinguishing cues in `usage_note`, verified in emitted `W3`/`W4` packets). If meaning remains unclear, escalate as an open question at the `W2` gate instead of defaulting to `Branch C`; use longest-match to locate overlapping entries, never to adjudicate sense blindly.
- **Negative Example:** Running blind `Replace All` in `W4`/`W5` across all occurrences of an ambiguous root word, or forcing a work title and an ordinary verb sharing the same root to share one rigid string.
- **Active Consumer:** `core/workflow/stages/W2_TERMINOLOGY.md`, `core/workflow/stages/W3_DIRECT_TRANSLATION.md`, `core/workflow/stages/W4_READER_QA.md`

### `RC-04` — Mega-Chapter Sub-Chunk Seam & Continuation Drift
- **Trigger:** `batch w3-next --lines START END` splits an oversized chapter into sequential line ranges, or parallel chunks cross an unvalidated seam where the immediately preceding segment is not yet finalized.
- **Check.** Compare the last translated line with the next source fragment. Preserve the speaker and avoid duplicated joins or skipped dialogue.
- **Handling Protocol:** Continuation sub-chunks MUST suppress duplicate chapter headings and maintain pronoun, tense, and politeness register from the real preceding tail (or flag an unavailable seam clearly and translate independent passages). Inspect both sides of every split seam before `integrity merge-w3-direct` and verify seam continuity explicitly in `W4`. Never cascade metadata invalidation across unrelated downstream chunks when repairing an isolated line.
- **Negative Example:** Emitting a second chapter heading inside the continuation half of a split chapter or shifting tense/pronouns mid-scene.
- **Active Consumer:** `core/workflow/stages/W3_DIRECT_TRANSLATION.md`, `core/workflow/subagents/w3-chunk-translator.md`, `core/workflow/stages/W4_READER_QA.md`

### `RC-05` — High-Density LitRPG / System UI / Stat-Table & Dual-Layer Ruby Formatting
- **Trigger:** Source chapters contain bracketed system prompts, skill trees, attribute tables, numeric progression blocks, Korean spoken-vs-thought quote pairs (`"..."` vs `'...'`), Japanese dual-meaning ruby/furigana (`｜怪物《ともだち》`), or in-universe forum/censorship jokes (`**`, `[已屏蔽]`) where delimiters or second layers risk collapsing.
- **Evidence Required:** Literal source excerpts from `SOURCE_CLEAN.txt` (inspected via `batch slice-window` or `w3-next` `input.md`).
- **Handling Protocol:** Consult read-only Cold-Shelf `presets/genres/`, source/target guides, `DOMAIN_ERRORS_AND_LORE.md`, and `NEGATIVE_KEEP.jsonl`. Preserve structural channels (`[ ]`, table pipes, line breaks, bidi isolation for RTL targets), keep dual-meaning ruby layers and thought-vs-speech boundaries intact, and verify stat labels and numeric rows during `W3` self-check and `W4` review.
- **Negative Example:** Stripping Japanese gikun ruby blindly before `W2`, collapsing Korean `'...'` silent thoughts into spoken `"..."`, or paraphrasing structured stat tables into run-on prose.
- **Active Consumer:** `presets/genres/`, `core/workflow/stages/W1_SOURCE.md`, `core/workflow/stages/W3_DIRECT_TRANSLATION.md`, `core/workflow/stages/W4_READER_QA.md`

### `RC-06` — Post-Delivery Decision Change
- **Trigger:** The operator revises a name, title, or relationship after earlier chapters have already been delivered or circulated.
- **Evidence Required:** Compare the original decision, edition, delivered text, chapter range, and revised request. Clarify whether the change applies prospectively (`from_chapter`), to the current batch, or retrospectively whenever that choice changes the scope of work.
- **Handling Protocol:** Keep prior delivered copies and their provenance intact (including real text under `history/posted_readers` when referenced). Inspect earlier and current passages separately. Preview affected titles, aliases, and inflections alongside an unaffected usage before applying edits (`patch apply-reader` / `bulk-replace`). Review the modified scope and deliver a fresh export (`export w5-export`) only when requested.
- **Negative Example:** Retroactively overwriting a childhood nickname inside a flashback after a character's coronation, erasing story chronology.
- **Active Consumer:** `W2` resolves scope, `W4` verifies meaning, `W5` delivers, and `W6` retains the decision and exceptions. External site updates require separate explicit authorization.

---

## 2. `NEVER_COLD_SHELF` Safety Boundary (Always-On Core)

Keep these protections active even when no rare case applies:
1. Immutable `SOURCE/ORIGINAL/`, `SOURCE/WITNESSES/`, and post-`RAW0` bound batch inputs (lane lock once `RAW0` is locked).
2. Strict novel isolation. Only Main at NEW may consult general methods under NEW.md. Never transfer story data or open another novel’s Master, CAST, SOURCE or batches.
3. Zero blind `Replace All` (read context; honor `NEGATIVE_KEEP.jsonl`, `Protected Choices`, and deliberate user edits).
4. No fake passing states (`FORMAT_PASS != SEMANTIC_PASS`, `SELF_REVIEW != INDEPENDENT`, `BLIND_READER != INDEPENDENT`; never self-grade a translation in the same session/context).
5. Preserve earlier deliveries, historical `POSTED` evidence (`posted_reader_relpath`), and settled choices; verify any live remote destination independently before writing.
6. Guard canonical writes, enforce path containment (`F14`), inspect before/after diffs, and reconcile interrupted intents (`batch resume` read-only / `recover --novel X --intent filename`) before retrying.
7. Keep project decisions local. Share only a sanitized reproduction of a general tool defect.
