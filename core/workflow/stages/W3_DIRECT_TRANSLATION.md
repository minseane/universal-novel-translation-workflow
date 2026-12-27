# Stage `W3` — Direct Translation (`W3_DIRECT`) & Pre-Translated Input (`manual`)

No prose QA; narrow user edits use machine check, reusable rules follow [independent-qa-reviewer.md](../subagents/independent-qa-reviewer.md) (`core/workflow/subagents/independent-qa-reviewer.md`, Section `W6 & Knowledge`).

`python -B untw.py batch w3-next --novel demo --batch C1_2 --chunk-id a --chapters 1`

`W3` translates the locked source slice preserving voice, meaning, relations, and continuity — or validates a user-supplied draft via `integrity intake-raw0 --origin manual` — then delivers immutable `RAW0` to independent `W4` review ([W4_READER_QA.md](W4_READER_QA.md)).

- **Sizing & Scaling:** `5–8k` source chars/chunk; cluster target `18–24k` Chinese (`zh`), `21.6–28.8k` Japanese (`ja`), `36–48k` English (`en`) scaled by `source_density_factor / 0.5` (~70% on 200k window or after truncation/compaction/error rise). Parallelize independent clusters; translate sequentially inside each with a fresh worker per new cluster.

---

## 1. Pre-Translated Manual Input (`integrity intake-raw0 --origin manual`)

- Ingest via `python -B untw.py integrity intake-raw0 --novel <id> --batch <id> --raw0 <file> --origin manual`.
- **No lane creation, dummy delivery, or silent fallback** on wrong Direct `w3_merged_sha` (enforced by tool; default Direct requires matching `w3_merged_sha` and blocks clear editorial/OCR markers). Resolve live partial dispatches, chunks, or merges before switching input.
- Both paths verify batch/edition/source, UTF-8, chapter order, body completeness, confirmed `TITLE_ONLY`, language, and spacing. Identical bytes + matching source return **NOOP before new-write guards** (preserving origin); mismatch rejects. For `--origin manual`, clear editorial/OCR markers do **not** block intake — the tool surfaces count and coordinates prominently (even on `NOOP`) so W4 repairs them on the draft without mutating `RAW0`, waiving checks, or relabeling Direct as `manual`. First write binds `RAW0` once.
- Open prose on any anomaly around preserved names, symbols, or shared-script pairs (`zh`/`ja`, `ko`/`zh`). Partial output: keep valid chapters, request missing ones only — never auto-translate over them.
- **Handoff to `W4`:** `manual` batches must not inherit stale Direct sample guidance or `newterms`.

---

## 2. Direct Agent Translation (`agent_direct`, Role `w3-chunk-translator`)

New batches neither write nor display `w3_lane`/`w3_adapter`; readiness depends on real source, partial dispatches, merges, and `RAW0`. `w3-chunk-translator` is the **only** worker role — no separate `w3-plan`, no polishing chain, and no self-grading as `W4`.

### Craft & Self-Check
- Consult frozen 3D presets (`presets/source_languages/<code>/qa_guide.md`, `presets/target_languages/<code>/style_guide.md`, `presets/genres/`) as needed; preserve overrides. Follow target conventions for dashes, dialogue, and interruptions; compare dialogue quotation marks against source and project conventions; pick interjections by speaker/mood; keep deliberate echoes/catchphrases while fixing mechanical repetition; apply preferred speech/gesture grouping from sample 1, separate speakers, keep shared title stems, image anchors, break dialogue, and approved author-notice scope; avoid formatting marks in plain text.
- **Damaged/OCR source:** Translate naturally when still readable. If genuinely broken, log exact location and flanking sentences outside prose in `staging/W3_HANDOFF.md` and never insert editorial/OCR placeholder markers into story prose (keep legitimate game/system `[...]` tags intact); prefer **grounded smooth join -> natural trail-off -> omit only the broken span**.
- Read lead-in, scene, and relevant lore to track observer, speaker, and knowledge state; separate speech, thought, and narration at re-entry. Preserve subtext, negation, polarity, certainty, irony, pacing, and dialogue/thought boundaries.
- Re-read in natural target flow and fix issues immediately (lookups and revisiting earlier lines allowed; keep pun explanations outside prose). Before returning, cross-check output against source for completeness, dialogue fidelity, voice, order, and seam flow — fix known defects immediately, check earlier lines for the same root cause, and flag related threads (never push known defects to `W4`). Forward genuinely under-determined passages in `staging/W3_HANDOFF.md` with **chapter, short locator, and exact issue** (kept per chunk across session breaks with exact deduplication).

### Sample-First Calibration (`Sample Gate` — Mandatory Unless `--direct`)
- **One translator drafts the first 5 in-scope chapters** per Direct batch (all if shorter). Resolve clear cases from source (translate system text, preserve framing) without pre-approval. Wait for sample approval before continuing. Skip only on explicit request (`--direct`).
- After feedback/approval:
  1. Update affected sample chapters.
  2. Write locked decisions (including dialogue quote style, title casing) **plus a revised sample excerpt** into `sample_guidance.md` and pass via `--sample-guidance <file>` (keep inherited voice in general style guidance; pass `--sample-guidance` after feedback or with `--direct` when skipping).
  3. Compare active CAST with issued input (including characters absent from sample — a new line does not displace stale wording), refresh affected projections, and **reopen actual issued packets**.
  4. Keep the sample translator to one cluster; if the sample exceeds the soft target, finish it and stop that translator. Never continue with stale guidance.
- Sample size does not set chunk size. Preserve `work_order_id` on metadata changes. Fresh translators compare openings with the real sample. Main spot-checks as needed. No per-worker chapter reread or second gate. Continue through the batch.

### Real Continuity Tails (`prev_tail`)
- **Within batch:** Tail of the immediately preceding valid recorded translation (including prior segment of a split mega-chapter); target tail for continuity, source tail for CAST.
- **Across batches:** Latest verified Reader (if only a source seam exists, pass an approved target excerpt as sample guidance; reissue cannot discover arbitrary staging files).
- **Missing preceding segment:** Adjacent source + next opening if available, clearly labeled context vs target; inspect seam once both sides exist. Never cap tails to `min(3)` or inject `continuity_pin` noise.

---

## 3. Dispatch, Validation, Recording & Scoped Rework

1. **Dispatch (`w3-next`):**
   `python -B untw.py batch w3-next --novel <id> --batch <id> --chunk-id <id> --chapters <expr> [--lines START END] [--sample-guidance <file>] [--direct] [--reissue]`
   - Previewing splits never overwrites completed work; undelivered chunks resize for language density (`--check-only` previews scope only — verify issued input before translating).
   - Assign a coherent cluster once to one translator working in sequence (writing only new text). Supply `brief` + ordered `read_parts` when present (if empty/unsplit, fall back to `input.md`/pack; **do not re-read samples already embedded in the brief/pack**); open `read_parts` together in order and resume at cutoffs. Split mega-chapters with `--lines START END` (continuations suppress duplicate headings and stay with the **same translator**).
   - Pre-issued inputs cannot pick up new term decisions: split at real dependencies and pass updated choices/seams first. Use `--same-worker-prev ID` ONLY for contiguous preassigned chunks in the same live session, worker, and brief; after a switch, lost context, or interruption, use `--reissue` without it and recheck the seam.
2. **Recovery (`RESUME FIRST — RE-DISPATCH LAST`):** Per `AGENTS.md` §4, inspect `batch resume`, live sessions, transcripts, and disk outputs before `--reissue`. Keep `staging/W3_HANDOFF.md` per chunk across session breaks with exact deduplication. Give fresh workers full scene context and provisional terms.
3. **Validate & Record (`w3-record`):** `python -B untw.py batch w3-record --novel <id> --batch <id> --chunk-id <id> --output <file> [--newterms <tsv>]`. Record completed chunks in order once real output exists (no translator IDs, contamination markers, empty TSVs, or proof files; disjoint outputs; never execute prose). `validate-w3-chunk`/`w3-record` block clear editorial/OCR placeholder markers (visible title/body before bracket stripping; keeps valid system tags) and run spacing/quote checks (using local `quotes` and `_open_dialogue`, never `_quote_balance`; filtering notes/exceptions before source-script warnings). Compare flagged source and target before explaining warnings.
4. **Scoped Rework:** Never invalidate downstream chunks for earlier metadata changes (outside-seam punctuation leaves later chunks intact; relation change inspects seam + affected address forms, incl. distant scenes). Block stale output from overwriting a reissued chunk.

---

## 4. Merge, Adjudication & Hand Off to Independent `W4`

1. **Merge (`integrity merge-w3-direct --novel <id> --batch <id>`):** Hard guards for missing data, wrong range, or mismatched files. Treat paragraph-merge, leftover-source-char, repetition, quote, and length alerts as **signals to open and read the passage** — never block merge solely on counts/ratios or add permanent exceptions just to pass. Compare suggested terms against source scenes and active intervals: keep grounded polysemy (e.g., poem `"Returning Soul"` vs verb `"returning soul"`; two attested names without inventing a third epithet), unify drift, honor locks.
2. **Pre-Intake Seam & Mark Check:** Read **two nonblank lines each side of every merge seam** (expanding for speaker changes); check `\n{3,}`, straight quotes, `——`, and opening/closing marks by chapter against source and project conventions (Direct and `manual`). Repair, record, and re-merge affected chunks.
3. **Lock `RAW0` (`integrity intake-raw0`):** Preserve accepted text. Read opening, joins, ending and `staging/w3_newterms_merged.json` if present. Quote actual merged headings. Compare recurring address across clusters. Give W4 both conflicting forms with chapter, sentence and condition in `staging/W3_HANDOFF.md`, plus all `check_seam` (including splits), provisional terms, doubts, exceptions and suspect anchors. No QA coaching. Remove only authorized, unreferenced `temp_merged_files` from this run.
4. **Fresh Independent `W4`:** Open a fresh `W4` session (`batch begin-w4` + `radar scan --draft`; translating and self-grading in the same context is forbidden). At handoff, state what was checked, quote **1–2 short post-sample excerpts**, and recommend a fresh `W4` session.
