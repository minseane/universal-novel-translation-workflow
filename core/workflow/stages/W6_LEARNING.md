# Stage `W6` — Learn Enough for the Novel, Fix the Real Cause

Independent QA · `core/workflow/subagents/independent-qa-reviewer.md` + `core/workflow/subagents/qa/w5-w6.md`. Before every batch close including preparation/draft, review actual decisions, recurrent defects and open work within the completed scope. If nothing new, say so briefly and close without new files or QA. Otherwise review before writing and defer closure until approved. Re-exporting a closed batch needs no new review.

Keep narrative conventions and rhythm in canon. Domain holds recurring traps and lore by milestone with ID references. Merge duplication at any size. Review canon growth above 6 KiB UTF-8. Above 10 KiB hold additions for review and request an exception for unique knowledge. Never truncate or cap Domain. Send both old and new CAST rows with patch relation --check-only previews. Hashes alone are insufficient. On `preview_omitted`, compare complete CAST and payload rows by ID. Match before_sha and after_sha across preview and write. The calls hold separate locks.

Record lasting decisions where they are used. Edit CANON_STYLE.md directly for narrative style and examples or DOMAIN_ERRORS_AND_LORE.md for lore and pitfalls. Read the relevant one. Use patch term for names, voice and intervals. NEGATIVE_KEEP.jsonl is contextual advice. Update obsolete exceptions. For repeated errors distinguish wrong knowledge from missing delivery or misuse. Check a contrasting case. Report Core defects separately.
Use patch relation by stable ID in CAST_RELATIONS.json for each attested direction or shared condition. Distinguish narrative reference from directed address. Preserve valid milestones and exceptions. Merge duplicates, retire superseded wording in the active brief and check both a return scene and a legitimate change of perspective.

`python -B untw.py batch glossary-query --novel demo --chapters 1 --query 星川`

**Guiding question:** *Next time, who will do what better because of this experience?*

Draw from what worked well, user feedback, false-positive/over-corrected edits, publishing habits, and handoff/takeover friction — not every run needs every category. Prioritize issues causing cascading defects or high-impact recurrence. An export alone is no reason to modify project knowledge; if a one-off typo or misread is already fixed with no wider consequence, stop there.

| Experience Source | Project Update Destination | How to Verify It Reached the Consumer |
|---|---|---|
| `NEW`, takeover | Correct edition, active reader copy, wrong mixin, misunderstood voice -> `NOVEL_PROFILE` or `CANON_STYLE.md` (recording effective scope). | Reopen the novel and confirm AI inherits choices and patterns without re-surveying. Never modify the shared preset library. |
| `W1` | Repeated headings, mid-scene dividers, side-chapter numbering, OCR confusion -> profile, false-heading guards, `CHAPTER_MAP.csv`, or source notes. | Check parser output on the past failure plus nearby true headings/scene breaks and the next range. Never auto-resplit history or mutate original `SOURCE`. |
| `W2` | Aliases, ordinary senses, nicknames, IP conditions, relationship direction, role-change milestones -> `MASTER_GLOSSARY.json` and `CAST_RELATIONS.json`. | Query via variants and long compounds; confirm Direct, app, or W4 packages still receive the condition. |
| `W3` | POV, humor/wordplay, voice shifts across settings, scene-bridging lines, intentional dual names for one character -> `CANON_STYLE.md` for conventions, `DOMAIN_ERRORS_AND_LORE.md` for specific traps. | Check fresh analogous scenes with different wording (re-translating the old line only proves example reuse). |
| `W4` | Identifying speaker groups, mis-grouped families, correct lines frequently false-flagged -> `DOMAIN_ERRORS_AND_LORE.md` or active review instructions; use `NEGATIVE_KEEP.jsonl` only to protect a specific passage. | Open the QA scene and confirm the exception survives while adjacent real defects remain visible. |
| `W5` | Single-channel style preference, author-note policy, note rendering, forward-only rename scope -> `export_profile`, `author_note_policy`, novel conventions, or existing destination config. | Inspect the rendered output for that channel while `Reader` and other destinations stay unchanged. Never learn posting/delete consent or credentials from prior runs. |
| W6, continuity | Reconcile overlapping guidance in the file that supplies it. Preserve scope changes and counterexamples. | Reopen the next applicable scene and a contrasting one. |

## Teach Discrimination, Avoid Accumulating Reminders
When drafting a diff, open the source and target lines. Distinguish direct evidence from summaries. Cross-check counterparts across Master, CAST, CANON and DOMAIN with a contrasting case. Avoid global bans based on different source phrases. Distinguish pronouns by context (zh→vi example: 她 versus 祂) and masking in Reader from export-only rules.

1. **Trace to Actual Historical Inputs:** Put `SOURCE`, surrounding scene, `RAW0`, `Reader`, delta, user feedback, and whatever W2/W3 inputs exist beside what the AI **actually received at that time**. Do not require archiving packs or reconstructing evidence solely for W6. Today's `MASTER_GLOSSARY.json` cannot prove what yesterday's translator received; state missing evidence plainly.
   - Wrong decision -> repair at the decision source.
   - Right decision never reached the worker -> fix selection, aliases, truncation, or delivery within authority, or report a shared tool defect.
   - Guidance was present and clear -> inspect how speaker, referent, and context were judged before adding an exception. Do not blame a model without evidence.
2. **Discriminate Instead of Blacklisting:** Teach directional and contextual distinctions (e.g., antagonistic register vs. allied register, default naming convention with explicit contextual/pronoun allowances, source segmentation, homophones, loanwords, and regional profanity exceptions) rather than blacklisting words or imposing novel-specific experimental canon across projects.
3. **Refine Before Adding:** Improve existing wording before adding new rules; merge rules with identical meaning and conditions; preserve rare exceptions, discriminative examples, and valid earlier-arc knowledge. Move expired operational items to existing issue/history records only when still useful. Impose no arbitrary example cap, no triplicating one rule across three files, and no automated truncation. Keep chapter anchors and exceptions in lessons. Omit logs, run IDs, operational counts, internal paths and unverified guesses.
   Check both terminology and guidance. Correct each layer that is wrong. Keep names, senses, usage conditions (`usage_note`) and scope in `MASTER_GLOSSARY.json`. Add only independent lessons to lore (reference the ID) or style guidance to canon.
4. **Never Spawn Work from Stale Counters:** Do **not** depend on a permanent close-time `w6_signals_summary` (`_collect_w6_signals_summary`) or non-zero counts in old W3 newterm tables or resolved queues to open W6 work. Start from real user questions, feedback, latest decisions, and processed outcomes. Open items pass forward through current state; do not build a new queue or run W6 just to clear counters.

## Narrow Exceptions (`NEGATIVE_KEEP`) & Real Effect
Keep three concerns strictly separate:
- Keep contextual advice tied to the smallest meaningful passage with chapter, edition and reason. Reassess the actual scene when a user changes a choice. Learn only within this novel. Report Core issues separately.
- **Location anchoring:** Store chapter separately from line coordinate (`L<n>` per active mode). Legacy combined forms may be read only after verifying chapter and actual text (handling absolute line, nonempty index, and quote cleanly). If inserted lines shift coordinates, relocate via unique neighboring context. When ambiguous, preserve the risky span and flag for manual review — never exempt an entire chapter or grab the first digit.
- **Radar signal matching:** Use one consistent locus-resolution model across radar, QA packages, and patches. Suppress an alert **only** when matched to the exact occurrence and matching condition. Equal paragraph counts across source and target do not prove 1:1 sentence correspondence; one paragraph can hold multiple occurrences plus an adjacent real defect — keep warnings on other occurrences. For chapter-level target-absence checks that cannot be reliably mapped to a source sentence, keep surfacing the suspect alongside the exception for AI cross-check. Never use `reason` or `verdict_tag` as match keywords, and do not add fields such as `source_term` solely to silence alerts unless proven necessary by a real case.

## Authorized Commits & Evidence-Tiered Claims
- Edit the relevant project knowledge in place and read it back.

Match claims strictly to evidence:
- **Saved only:** Explain the lesson, its scope and a practical example. Keep internal files and identifiers private.
- **Checked downstream package:** Report what the next consumer will see.
- **Improved translation/workflow:** Claim **only** after observed use on a past failure, a fresh analogous scene with different wording, or a discriminating exception. Reusing the next real batch is valid — do not mandate A/B tests or scorecard files. State limitations immediately whenever the next stage has not run yet.

Even after corrections, compare the actual RAW0 passage, delivered brief and current reading copy before deciding whether the translation or a later edit introduced the issue.

Name the next chapter and the decisions that carry forward.

Match rule_id, speakers, range and effective period before merging in place. Check the last two KEEP records against the Reader. Use absolute_line with file-wide L<n> or a unique anchor_quote. Never copy a compound locator.

Verify accepted lessons and related cases. The stage field alone cannot prove completion.

Before any durable lesson Main sends the relevant proposed style, lore, profile and exception diffs and glossary patch term --check-only preview directly by message to one independent QA inheriting Main. No draft file. Check root cause, actual coverage, counterexamples, consistency across targets, branches and time, and missed lessons. Anchor by volume and chapter or chapter plus short excerpt. Write only after approval, verify results, delta ≤1. Exempt read-only work and narrow W4/W5 notes with no rule change.

For a v2 relationship change, include the `patch relation --check-only` result in the same direct diff. Test a change of audience and an exception at the next relevant appearance after writing.
