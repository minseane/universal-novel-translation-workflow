# Stage `W6` — Learn Enough for the Novel, Fix the Real Cause

Skip reading for unchanged closure. To add, edit or review a reusable rule, Main and QA read applicable guides, current Canon and the diff. Keep shared craft rules out of Canon.

Independent QA (`core/workflow/subagents/independent-qa-reviewer.md`, Section `W6 & Knowledge`). Before every `batch close` (incl. `preparation/draft`), review actual decisions, recurrent defects, and open work. If nothing new or only narrow notes preserving user wording and behavior, say so briefly and close **without new files or QA**. Only impactful reusable rule changes take **one independent pass** (mid-tier High, by message, no draft file, no default Delta); unresolved proposals stay unwritten. **Do not block batch closure for ceremony.** Re-exporting a closed batch needs no new review.

`python -B untw.py batch glossary-query --novel demo --chapters 1 --query 星川`

**Guiding question:** *Next time, who will do what better because of this experience?*

Draw from what worked, user feedback, over-corrected edits, publishing habits, and handoff friction — prioritize cascading or high-impact recurring issues; an export alone or already-fixed typo needs no rule. Record lasting decisions where used: edit `CANON_STYLE.md` for narrative conventions, rhythm, and examples; `DOMAIN_ERRORS_AND_LORE.md` for recurring traps and lore by milestone (with ID refs). Use `patch term` for names, senses, `usage_note`, voice, and intervals; `patch relation` by stable ID in `CAST_RELATIONS.json` for attested directed address or shared conditions (separating narration from directed address, preserving milestones/exceptions). `NEGATIVE_KEEP.jsonl` holds contextual advice (update obsolete entries). Merge duplication at any size. **Growth above 8 KiB UTF-8 in canon only reminds to review duplication — the 10 KiB hard block is retired.** Never truncate or cap Domain. **Intentional drafts are allowed.** Report Core defects separately; W6 never edits Core.

| Experience Source | Project Update Destination | How to Verify It Reached the Consumer |
|---|---|---|
| `NEW`, takeover | Edition, active reader copy, wrong mixin, voice -> `NOVEL_PROFILE` / `CANON_STYLE.md` (with scope). | Reopen novel; confirm inheritance without re-surveying. Never edit shared presets. |
| `W1` | Repeated headings, mid-scene dividers, side-chapter numbering, OCR -> profile, false-heading guards, `CHAPTER_MAP.csv`, source notes. | Check parser on past failure, nearby true headings/breaks, and next range. Never auto-resplit history or mutate `SOURCE`. |
| `W2` | Aliases, ordinary senses, nicknames, IP conditions, direction, milestones -> `MASTER_GLOSSARY.json`, `CAST_RELATIONS.json`. | Query variants and long compounds; confirm Direct/`W4` packets receive the condition. |
| `W3` | POV, wordplay, voice shifts, scene-bridging lines, dual names -> `CANON_STYLE.md` (conventions), `DOMAIN_ERRORS_AND_LORE.md` (traps). | Check fresh analogous scenes with different wording (re-translating the old line only proves example reuse). |
| `W4` | Speaker groups, mis-grouped families, false-flagged lines -> `DOMAIN_ERRORS_AND_LORE.md` / active review instructions; `NEGATIVE_KEEP.jsonl` only for a specific passage. | Open QA scene; confirm exception survives while adjacent real defects stay visible. |
| `W5` | Single-channel style, author-note policy, note rendering, forward-only rename -> `export_profile`, `author_note_policy`, novel conventions, destination config. | Inspect that channel's output while `Reader` and other destinations stay unchanged. Never learn posting/delete consent or credentials. |
| `W6`, continuity | Reconcile overlapping guidance where supplied; keep scope changes and counterexamples. | Reopen next applicable scene and a contrasting one. |

## Teach Discrimination, Avoid Accumulating Reminders
When drafting a diff, quote real source/target lines, keep decisions without Gate stamps, cross-check relevant knowledge with a counterexample, and compare `RAW0`, delivered brief, and live Reader even after edits to tell translation errors from later edit defects. For spelling changes search all fields including notes case-insensitively, judging each exception in context. Avoid global bans across different source phrases; distinguish pronouns by context (zh→vi: `她` vs `祂`) and Reader masking from export-only rules.

1. **Trace Historical Inputs:** Compare `SOURCE`, scene, `RAW0`, `Reader`, delta, feedback, and existing W2/W3 inputs against what the AI **actually received then** (do not archive packs solely for W6; today's `MASTER_GLOSSARY.json` cannot prove yesterday's input — state gaps plainly).
   - Wrong decision -> fix at decision source.
   - Right decision never reached worker -> fix selection, aliases, truncation, or delivery in authority, or report shared tool defect.
   - Clear guidance ignored -> check speaker, referent, and context judgment before adding exceptions; never blame a model without evidence.
2. **Discriminate Instead of Blacklisting:** Teach directional/contextual distinctions (antagonistic vs allied register, default naming with contextual/pronoun allowances, source segmentation, homophones, loanwords, regional profanity) instead of blacklisting words or imposing novel-specific canon elsewhere.
3. **Refine Before Adding:** Improve existing text first; match `rule_id`, speakers, range, and effective period before merging in place; retire superseded wording in active briefs; keep rare exceptions, discriminative examples, chapter anchors, and valid earlier-arc knowledge (move expired operational notes to issue/history records only if useful). No arbitrary example cap, no triplicating rules across files, no auto-truncation. Omit logs, run IDs, operational counts, internal paths, guesses. Fix each wrong layer (names/senses/`usage_note`/scope in `MASTER_GLOSSARY.json`; traps in lore with ID; style in canon).
4. **Ignore stale counters:** Old `w6_signals_summary`, W3 term counts and resolved queues trigger no work. Follow questions, feedback, decisions and actual outcomes. Check lessons and related cases, never infer completion from `stage` or create queues.

## Narrow Exceptions (`NEGATIVE_KEEP`) & Real Effect
- **Smallest span:** Tie advice to the smallest meaningful passage with chapter, edition, and reason; reassess the scene when the user changes a choice. Learn only within this novel.
- **Location anchoring:** Store chapter separately from line coordinate (`absolute_line` with file-wide `L<n>` or unique `anchor_quote`; never copy a compound locator). Legacy combined forms require verifying chapter and text; relocate shifted coordinates via unique neighbors; when ambiguous, preserve risky span and flag for review (never exempt whole chapters or grab the first digit). Check the last two KEEP records against Reader.
- **Radar matching:** One locus-resolution model across radar, QA packages, and patches. Suppress alerts **only** on exact occurrence and matching condition (equal paragraph counts never prove 1:1 alignment; one paragraph can hold multiple occurrences plus an adjacent real defect). Keep surfacing unmapped chapter-level target-absence suspects alongside exceptions. Never use `reason` or `verdict_tag` as match keywords, and do not add fields like `source_term` solely to silence alerts.

## Authorized Commits & Evidence-Tiered Claims
- **Before writing:** Main checks hits in both directions. Send the resolved `presets/source_languages/<code>/qa_guide.md`, `presets/target_languages/<code>/style_guide.md`, relevant genre guide, current Canon, diff, source sentences and final Reader scenes without edit rationale. Compare matching revisions. For each changed existing ID send before/after JSON from `before_diff` and the proposal, or query within scope. Never guess lines. Trace superseded rules through knowledge and Readers. Report affected edits or re-exports. Never silently change old batches or repost.
  - **Profile changes:** If any of `NOVEL_PROFILE.json`, `CANON_STYLE.md` or `DOMAIN_ERRORS_AND_LORE.md` changes, Main compares old and new names, IDs and milestones. Send all three current files plus the diff to the same reviewer. Ask them to apply the change to the next batch and follow unchanged references too. Main verifies external targets.
  - **Master, CAST, KEEP:** Send W2 ID slices and real scenes. Changes confined to these need no extra trio. Include warnings, IDs, `patch term --check-only` previews or old and new CAST rows from `patch relation --check-only`. For `preview_omitted` compare complete CAST and payload rows by ID. Anchor by volume/chapter or chapter and excerpt. Avoid whole Master dumps and per-row fetches.
- Edit project knowledge in place and read it back; for CAST, test a return scene, audience/perspective shift, and an exception at the next appearance. Name the next chapter and carried-forward decisions.
- **Evidence-tiered claims:**
  - **Saved only:** State lesson, scope, and example (keep internal files/IDs private).
  - **Checked downstream package:** Report what the next consumer will see.
  - **Improved translation/workflow:** Claim **only** after observed use on a past failure, fresh analogous scene with different wording, or discriminating exception (next real batch suffices — no mandatory A/B tests/scorecards; state limits if next stage has not run).
- `batch close` auto-cleans regenerable temporary artifacts of the closed batch only (keeping `*HANDOFF*`, legacy `sample_guidance`, `W1_NOTES.md`, and non-regenerable files; `--keep-staging` supported, no retroactive cleanup).
