# W3 · Translate the story

Main coordinating only is exempt. Pass both language guides from `guide_paths` to the translator to read in full. Use Canon in `brief_<sha16>.md` once per cluster. Reopen only when missing or changed. Apply only the matching source subsection in the target guide. Use shared rules for all sources.

No prose QA; narrow user edits use machine check, reusable rules follow [independent-qa-reviewer.md](../subagents/independent-qa-reviewer.md) (`core/workflow/subagents/independent-qa-reviewer.md`, Section `W6 & Knowledge`).

`python -B untw.py batch --json w3-next --novel demo --batch C1_2 --chunk-id a --chapters 1`

After W1 and W2, translate the agreed scope in parallel. Preserve meaning, voice, relationships and continuity. Hand immutable `RAW0` to a fresh [W4](W4_READER_QA.md) chat.

- **Sizing & Scaling:** `5–8k` source chars/chunk; cluster target `18–24k` Chinese (`zh`), `21.6–28.8k` Japanese (`ja`), `36–48k` English (`en`) scaled by `source_density_factor / 0.5` (~70% on 200k window or after truncation/compaction/error rise). Parallelize independent clusters; translate sequentially inside each with a fresh worker per new cluster.

---

## 1. Translation and RAW0 requirements

- Check W1 source and W2 terminology sign-off first. Require a matching `w3_merged_sha` for W3 merges. Never bypass a mismatch or overwrite work in progress.
- If the user supplies an external translation, use `integrity intake-raw0 --origin manual` (see [CLI_INTERFACE.md](../helpers/CLI_INTERFACE.md)).
- Verify edition, source, UTF-8, chapter order, body completeness, confirmed `TITLE_ONLY`, language and spacing. Block clear editorial/OCR markers. Bind `RAW0` once. Matching bytes and source return NOOP with origin preserved. Reject mismatches.
- Open prose on any anomaly around preserved names, symbols, or shared-script pairs (`zh`/`ja`, `ko`/`zh`). Partial output: keep valid chapters, request missing ones only — never auto-translate over them.

---

## 2. Direct Agent Translation (`agent_direct`, Role `w3-chunk-translator`)

New batches neither write nor display `w3_lane`/`w3_adapter`; readiness depends on real source, partial dispatches, merges, and `RAW0`. `w3-chunk-translator` is the **only** worker role — no separate `w3-plan`, no polishing chain, and no self-grading as `W4`.

### Craft & Self-Check
- Follow target conventions for dashes, dialogue, and interruptions; compare dialogue quotation marks against source and project conventions; pick interjections by speaker/mood; keep deliberate echoes/catchphrases while fixing mechanical repetition; apply scene-specific speech/gesture grouping, separate speakers, keep shared title stems, image anchors, break dialogue, and approved author-notice scope; avoid formatting marks in plain text. Check the chosen genre as needed. Honor project overrides. Use the target style guide for plain titles, dialogue, notes and author messages. Preserve interruptions and meaningful symbols.
- **Damaged/OCR source:** Translate naturally when still readable. If genuinely broken, send Main the exact location and flanking sentences outside the translation and never insert editorial/OCR placeholder markers into story prose (keep legitimate game/system `[...]` tags intact); prefer **grounded smooth join -> natural trail-off -> omit only the broken span**.
- Read lead-in, scene, and relevant lore to track observer, speaker, and knowledge state; separate speech, thought, and narration at re-entry. Preserve subtext, negation, polarity, certainty, irony, pacing, and dialogue/thought boundaries.
- Re-read in natural target flow and fix issues immediately (lookups and revisiting earlier lines allowed; keep pun explanations outside prose). Before returning, cross-check output against source for completeness, dialogue fidelity, voice, order, and seam flow — fix known defects immediately, check earlier lines for the same root cause, and flag related threads (never push known defects to `W4`). Send Main unresolved passages with **chapter, short locator, and exact issue**. Read the reply. If an unresolved public reference or slang sense could change the line, use only public keywords when permitted. Never send private drafts. If access or evidence is missing, locks conflict or several groups are affected, finish the chunk with the least speculative reading and no placeholders. Send Main the question, chapter and location at handoff.

### Translate the full batch in parallel
- Assign clusters by density from the outset. Translate system text, preserving its frame. Follow the scene and `CANON_STYLE.md`. Only confirmed reusable W4/W5 feedback carries forward via W6.
- At role definition and assignment use a complete in-scope Canon in the brief once. Reopen for gaps, changed scope, handoff or lost context. Match active CAST against issued input. Keep `work_order_id` on metadata changes, refresh and reopen affected packets.

### Real Continuity Tails (`prev_tail`)
- **Within batch:** Tail of the immediately preceding valid recorded translation (including prior segment of a split mega-chapter); target tail for continuity, source tail for CAST.
- **Across batches:** Latest verified Reader (if only a source seam exists, pass an approved target excerpt for continuity; reissue cannot discover arbitrary staging files).
- **Missing preceding segment:** Adjacent source + next opening if available, clearly labeled context vs target; inspect seam once both sides exist. Never cap tails to `min(3)` or inject `continuity_pin` noise.

---

## 3. Dispatch, Validation, Recording & Scoped Rework

1. **Dispatch (`w3-next`):**
   `python -B untw.py batch --json w3-next --novel <id> --batch <id> --chunk-id <id> --chapters <expr> [--lines START END] [--reissue]`
   - Previewing splits never overwrites completed work; undelivered chunks resize for language density (`--check-only` previews scope only — verify issued input before translating).
   - Assign a coherent cluster once to one translator working in sequence (writing only new text). Supply `brief` + ordered `read_parts` when present (if empty/unsplit, fall back to `input.md`/pack); open `read_parts` together in order and resume at cutoffs. Split mega-chapters with `--lines START END` (continuations suppress duplicate headings and stay with the **same translator**).
   - When ready, pre-issue 2–3 contiguous chunks for sequential translation by the same worker in one session and brief. Omit `--same-worker-prev` on the first. Point `--same-worker-prev ID` only to the preceding assigned chunk. Use the real tail for a recorded chunk. After worker or context loss, use `--reissue` without `--same-worker-prev` for missing work and check the seam. Stop before a new decision. Preserve the pinned brief.
2. **Recovery (`RESUME FIRST — RE-DISPATCH LAST`):** Per `AGENTS.md` §4, inspect `batch resume`, live sessions, transcripts, and disk outputs before `--reissue`. Only Main writes `staging/W3_HANDOFF.md`. Preserve notes by chunk across breaks and remove only exact duplicates. Give fresh workers full scene context and provisional terms. Pause new sessions on the limited model. After the wait or user/host confirmation of quota recovery, try one unfinished ID. Stop on another 429. Resume parallel work within the cap once it runs normally. An `errored` ID may recover. Use `batch resume`. Record complete files via `w3-record` only when no writer remains.
3. **Validate & Record (`w3-record`):** `python -B untw.py batch w3-record --novel <id> --batch <id> --chunk-id <id> --output <file> [--newterms <tsv>]`. Record completed chunks in order once real output exists (no translator IDs, contamination markers, empty TSVs, or proof files; disjoint outputs; never execute prose). `validate-w3-chunk`/`w3-record` block clear editorial/OCR placeholder markers (visible title/body before bracket stripping; keeps valid system tags) and run spacing/quote checks (using local `quotes` and `_open_dialogue`, never `_quote_balance`; filtering notes/exceptions before source-script warnings). Compare flagged source and target before explaining warnings.
4. **Scoped Rework:** Never invalidate downstream chunks for earlier metadata changes (outside-seam punctuation leaves later chunks intact; relation change inspects seam + affected address forms, incl. distant scenes). Block stale output from overwriting a reissued chunk.

---

## 4. Merge, Adjudication & Hand Off to Independent `W4`

1. **Merge (`integrity merge-w3-direct --novel <id> --batch <id>`):** Hard guards catch missing data, wrong range, or mismatched files. Treat paragraph, leftover-char, repetition, quote, and length alerts as signals to open and read — never block on counts/ratios alone or add permanent exceptions just to pass. Compare suggested terms against scenes and intervals: keep grounded polysemy, never invent a third epithet for two attested names, unify drift, honor locks.
2. **Pre-Intake Seam & Mark Check:** Read **two nonblank lines each side of every merge seam** (expanding for speaker changes); check `\n{3,}`, straight quotes, `——`, and opening/closing marks by chapter against source and project conventions. Repair, record, and re-merge affected chunks.
3. **Lock `RAW0` (`integrity intake-raw0`):** Preserve accepted text. Read opening, joins, ending and `staging/w3_newterms_merged.json` if present. Quote actual merged headings. Compare recurring address across clusters. Main gives W4 both conflicting forms with chapter, sentence and condition in `staging/W3_HANDOFF.md`, plus all `check_seam` (including splits), provisional terms, doubts, exceptions and suspect anchors. No QA coaching. Remove only authorized, unreferenced `temp_merged_files` from this run.
4. **Fresh Independent `W4`:** Open a fresh `W4` session (`batch begin-w4` + `radar scan --draft`; translating and self-grading in the same context is forbidden). At handoff, state what was checked, quote **1–2 short excerpts**, and recommend a fresh `W4` session.
