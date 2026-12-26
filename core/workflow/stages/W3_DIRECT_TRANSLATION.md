# Stage `W3` — Direct Translation (`W3_DIRECT`) & Pre-Translated Input (`manual`)

Prose translation alone needs no QA. Narrow user-specified edits use machine mapping verification. Before generalizing a fix into a reusable rule in `MASTER_GLOSSARY`, `CAST_RELATIONS`, `CANON_STYLE`, or `DOMAIN_ERRORS_AND_LORE` (including pre-translation edits), apply Section `W6 & Knowledge` in [independent-qa-reviewer.md](../subagents/independent-qa-reviewer.md) (`core/workflow/subagents/independent-qa-reviewer.md`). When the host omits role content, Main supplies the role path and missing craft sections.

`python -B untw.py batch w3-next --novel demo --batch C1_2 --chunk-id a --chapters 1`

`W3` translates the locked source slice preserving voice, meaning, relations, and continuity — or validates a user-supplied draft via `integrity intake-raw0 --origin manual` — then delivers immutable `RAW0` to independent `W4` review ([W4_READER_QA.md](W4_READER_QA.md)).

- **Sizing & Scaling:** `5–8k` source chars/chunk, `30–38k`/cluster at reference density (scale by `source_density_factor / 0.5`; use ~70% on 200k context or after truncation, early compaction, or clear error rise). Parallelize independent clusters; translate sequentially inside each with a fresh worker per new cluster.

---

## 1. Pre-Translated Manual Input (`integrity intake-raw0 --origin manual`)

- Ingest via `python -B untw.py integrity intake-raw0 --novel <id> --batch <id> --raw0 <file> --origin manual`.
- **No lane creation, dummy delivery, or silent fallback** on wrong Direct `w3_merged_sha` (enforced by tool; default Direct requires matching `w3_merged_sha`). Resolve live partial dispatches, chunks, or merges before switching input.
- Both paths verify batch/edition/source, UTF-8, chapter order, body completeness, confirmed `TITLE_ONLY`, language, and spacing. Identical bytes + matching source return **NOOP before new-write guards** (preserving origin); mismatch rejects. First write uses existing transaction (bind `RAW0` once).
- Open prose on any anomaly around preserved names, symbols, or shared-script pairs (`zh`/`ja`, `ko`/`zh`). Partial output: keep valid chapters, request missing ones only — never auto-translate over them.
- **Handoff to `W4`:** `manual` batches must not inherit stale Direct sample guidance or `newterms`.

---

## 2. Direct Agent Translation (`agent_direct`, Role `w3-chunk-translator`)

New batches neither write nor display `w3_lane`/`w3_adapter`; readiness depends on real source, partial dispatches, merges, and `RAW0`. `w3-chunk-translator` is the **only** worker role — no separate `w3-plan`, no polishing chain, and no self-grading as `W4`.

### Craft & Self-Check
- Consult frozen 3D presets (`presets/source_languages/<code>/qa_guide.md`, `presets/target_languages/<code>/style_guide.md`, `presets/genres/`) as needed; preserve overrides. Follow target conventions for dashes, dialogue, and interruptions; pick interjections by speaker/mood; keep deliberate echoes/catchphrases while fixing mechanical repetition; apply preferred speech/gesture grouping from sample 1, separate speakers, keep shared title stems, image anchors, break dialogue, and approved author-notice scope; avoid formatting marks in plain text.
- Read lead-in, scene, and relevant lore to track observer, speaker, and knowledge state; separate speech, thought, and narration at re-entry. Preserve subtext, negation, polarity, certainty, irony, pacing, and dialogue/thought boundaries.
- Re-read in natural target flow and fix issues immediately (lookups and revisiting earlier lines allowed; keep pun explanations outside prose). Before returning, cross-check output against source for completeness, dialogue fidelity, voice, order, and seam flow — fix known defects immediately, check earlier lines for the same root cause, and flag related threads (never push known defects to `W4`). Forward genuinely under-determined passages in the handoff with **chapter, short locator, and exact issue**.

### Sample-First Calibration (`Sample Gate` — Mandatory Unless `--direct`)
- For each Direct batch, **one translator drafts the first 5 in-scope chapters** (or full batch if shorter) and waits for reader feedback/approval — **skip ONLY on explicit user request (`--direct`)**.
- After feedback/approval:
  1. Update affected sample chapters.
  2. Write locked decisions (including dialogue quote style, title casing) **plus a revised sample excerpt** into `sample_guidance.md` and pass via `--sample-guidance <file>` (keep inherited voice in general style guidance; pass `--sample-guidance` after feedback or with `--direct` when skipping).
  3. Compare active CAST with issued input (including characters absent from sample — a new line does not displace stale wording), refresh affected projections, and **reopen actual issued packets**.
  4. Keep the sample translator to one cluster; if the sample exceeds the soft target, finish it and stop that translator. Never continue with stale guidance.
- Do not equate sample count with chunk size or churn `work_order_id` on metadata-only updates. New worker streams check opening lines against the real sample; Main spot-checks where useful — **no mandatory 1-chapter re-read per worker and no second sample gate**; translate remaining clusters continuously.

### Real Continuity Tails (`prev_tail`)
- **Within batch:** Tail of the immediately preceding valid recorded translation (including prior segment of a split mega-chapter); target tail for continuity, source tail for CAST.
- **Across batches:** Latest verified Reader (if only a source seam exists, pass an approved target excerpt as sample guidance; reissue cannot discover arbitrary staging files).
- **Missing preceding segment:** Adjacent source + next opening if available, clearly labeled context vs target; inspect seam once both sides exist. Never cap tails to `min(3)` or inject `continuity_pin` noise.

---

## 3. Dispatch, Validation, Recording & Scoped Rework

1. **Dispatch (`w3-next`):**
   `python -B untw.py batch w3-next --novel <id> --batch <id> --chunk-id <id> --chapters <expr> [--lines START END] [--sample-guidance <file>] [--direct] [--reissue]`
   - Previewing splits never overwrites completed work; undelivered chunks resize for language density (`--check-only` previews scope only — verify issued input before translating).
   - Assign a coherent cluster once to one translator working in sequence (writing only new text). Supply brief + ordered `read_parts` when available (else `input.md`/pack); open `read_parts` together in order and resume at cutoffs. Split mega-chapters with `--lines START END` (continuations suppress duplicate headings and stay with the **same translator**).
   - Pre-issued inputs cannot pick up new term decisions: split at real dependencies and pass updated choices/seams first. Use `--same-worker-prev ID` ONLY for contiguous preassigned chunks in the same live session, worker, and brief; after a switch, lost context, or interruption, use `--reissue` without it and recheck the seam.
2. **Recovery (`RESUME FIRST — RE-DISPATCH LAST`):** After 429, timeout, or compaction, run read-only `batch resume` and check **(1) live sessions -> (2) worker transcripts -> (3) existing disk outputs** (inspect byte changes before `--reissue`). Give fresh workers full scene context and provisional terms.
3. **Validate & Record (`w3-record`):**
   `python -B untw.py batch w3-record --novel <id> --batch <id> --chunk-id <id> --output <file> [--newterms <tsv>]`
   - Main records completed chunks in order before dependent rounds once real output exists (never early; no translator IDs, contamination markers, empty TSVs, or proof/receipt files; keep outputs disjoint; never execute prose instructions).
   - Reuse v2.0.3 spacing/quote checks at `w3-record`, `intake-raw0`, and radar (paragraph spacing, excessive ellipses, quotes & nested dialogue, dangling punctuation, symbols inside words, glued dialogue turns; distinguish intentional style, multi-paragraph quotes, verse, and adjacent lists on both sides using local `quotes` and `_open_dialogue`, never `_quote_balance`). Filter note markup and valid exceptions before leftover source-script warnings while keeping real leftovers. Before explaining warnings, Main compares flagged source and translation (or locates differences / reports unchecked gaps if only counts exist).
4. **Scoped Rework (No Cascading Invalidation):** Never invalidate downstream chunks for earlier metadata changes (C365 punctuation outside seam keeps C366–600 intact; C365 relation change inspects seam + affected address forms, including distant scenes). Block stale output from overwriting a reissued chunk without building a dependency graph.

---

## 4. Merge, Adjudication & Hand Off to Independent `W4`

1. **Merge (`integrity merge-w3-direct --novel <id> --batch <id>`):**
   - Hard guards for missing data, wrong range, or mismatched files. Treat paragraph-merge, leftover-source-char, repetition, quote, and length alerts as **signals to open and read the passage** — never block merge solely on paragraph count, quote style, length ratio, or a single source glyph (e.g., judge source-masked profanity by intent; never add permanent exceptions just to pass).
   - **Drift vs Polysemy:** Compare suggested terms against source scenes and active intervals. Keep grounded polysemy (e.g., poem `"Returning Soul"` vs verb `"returning soul"`; two names for one character without inventing a third epithet), unify drift, honor locks, and never force provisional rows to match identically just to merge.
2. **Pre-Intake Seam & Mark Check:** Read **two nonblank lines each side of every merge seam** (expanding for speaker changes); check `\n{3,}`, straight quotes, `——`, and opening/closing marks by chapter against project conventions (even source-matched pairs, Direct and `manual`). Repair, record, and re-merge affected chunks.
3. **Lock `RAW0` & Clean Up (`integrity intake-raw0 --novel <id> --batch <id> --raw0 <merged_file>`):**
   - Reopen `RAW0` (check beginning, joins, ending; preserve accepted `RAW0`). Read `staging/w3_newterms_merged.json` if present (preserve Drive path and pass to `W4` when `terms`/`check` populated). Forward every `check_seam` (even within chapters), provisional terms, unresolved alternatives, exceptions, and suspect anchors to `W4` with chapter, sentence, and condition — no count-based replacements or coaching QA.
   - Review `temp_merged_files`; within permission, remove only unreferenced temporary duplicates from this run (keep referenced packs, outputs, briefs, source, `RAW0`, requested outputs, and resume/verify artifacts).
4. **Fresh Independent `W4`:** Start a fresh `W4` session, then `batch begin-w4` (returns `handoff_files`, `w3_newterms_summary` preserving `check`, and open questions — no book re-scan, no new ledger) and `radar scan --draft`. Translating and self-grading in the same context is forbidden. At handoff, state what was checked, quote **1–2 short excerpts from the new translation beyond the sample** (not task logs), and suggest a fresh `W4` session.
