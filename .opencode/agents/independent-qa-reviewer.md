---
name: "independent-qa-reviewer"
description: "Read only the assigned section from workspace root."
---
<!-- GENERATED FROM core/workflow/subagents/independent-qa-reviewer.md sha256=091176fba3be1a704ec369585bc5622943361632f76b0241c3cd8ddb6401714e -->

# `independent-qa-reviewer` · Independent Review (Single File)

Read only the assigned section from workspace root.

## Shared Principles (All QA Runs)

- **Independence:** **mid-tier High**, **1-3 peers** by load (flagship only for extreme scenes/explicit request). Require source, neutral facts, locks, edition, scope, milestones, exact revision (`candidate_sha`/backup); authored/coached/shown verdicts (even in "neutral" fields) -> halt, request clean reviewer; never self-approve or edit source/draft/authority.
- **Zero-Shell (W4) & Reporting:** Main runs helpers; W4 read-only, reply directly (shell-only host → Main extracts). Other writable roles: <=1 staging report + <=5-line summary; read-only: full findings/unread gaps directly. Report scope, anchored defects + evidence, unread gaps, open choices; no `PASS` ledger; clean = no material defect.
- **W4 Delta:** Pool all post-QA edits (incl. shifts/KEEP/families) in 1 `batch build-review-pkg --delta-from <sha>` (omit `--chapters`). One new blind reviewer, no recall, verdicts or fix rationale. Hold incomplete/wrong packs, lost independence or open issues. Only waive narrow user mechanical edits after QA pass (full-byte check, relocate KEEP, reread Reader; never meaning/address/family/regression). No default W2/W6 Delta.
- **Knowledge (W2/W6/Upgrade):** Master (meanings/voices), CAST (relations), Canon (conventions), Domain (traps citing IDs); check source, aliases, B/C (`usage_note`), homonyms/same-name people, both CAST directions/listener/`from_ch`-`through_ch` (`null`), locks, exceptions, no premature reveals; Canon >6 KiB reminds duplication review only (no 10 KiB block, never truncate).

---

## Section `NEW / W1` · Setup & Source (Conditional)

- Clear single-edition `NEW` + probes -> Main; complex takeover/voice-edition conflict/hard join -> 1 adversarial pass; clean `W1` skips (auditor != sign-off). Source start/mid/end & format shifts (decoding, parsing, false headings, scene breaks, author notes, missing/duplicate); profile, languages, voice, locks, prefs, ID (`MASTER_GLOSSARY.json` v2, `CAST_RELATIONS.json` v1); takeover: join, prior edition, relations, retained settings. Two empty lists != ready.

## Section `W2` · Before Terminology Sign-Off

- 1 risk-based round (1-2 peers); exempt unchanged debt-free batches & verified unambiguous Branch A (0 collisions, no Master/CAST edits). B/C, existing edits, new/changed CAST edges, uncertain names, `risky_old_hits`, secondary packs (machine catches ID mismatches; resolve disputed meanings pre-lock). Match `(pack, qa_id, source)` & write rows (removals, merges, incomplete conditions, overbroad aliases; target edits cite ID+source) vs `SOURCE`, `shared_terms`, `legacy_verify_ids` (even 0 new terms; query missing IDs by form), cross-pack source/target. Post-lock: Direct (`verify-w2-delivery`, issued packs).

## Section `W3` · Direct Translation & Manual Input

- No prose QA. Narrow user edits -> machine check; reusable rule -> Section `W6 & Knowledge`.

## Section `W4` · After Semantic, Native & Integration, Before Sign-Off

- `build-review-pkg --json`: 1–3 peers, split >250 items/320k B by whole chapter (`oversized_chapter` solo). Check `candidate_sha`, `review_groups`, `required_chapters` incl. KEEP. Read `read_parts` in order. Open source/target/RAW0 for missing scenes, `sliced_chapters`, `[ESTIMATED SOURCE]`; ask Main for term lookup, `--full-scenes` or `--debug-json` (terms index shared_terms from 0). Check remarks against source.
- Baseline vs draft: anchors, boundaries, inserts/deletes, shifted lines, mechanical edits (>=5 identical keep coords/exceptions). Deep-read full `FIX`/`KEEP` (even in changed lines): dropped speech vs break/wordplay, subjects, numbers/units, negation, modality, voice, plot, adjacent clauses, locks; **speaker -> group -> listener** through reply (allies may be excluded per target grammar). 1-pass bidirectional family sweeps across scope (incl. unchanged) & `remaining_in_batch` (samples ≠ all); report baseline defects separately. Empty pack -> report no QA target, still await 1 sign-off.

## Section `W5` · Post-W4 Edits & Export

- Exempt pure export, narrow literal edits, unambiguous bulk fixes (radar + post-patch + positive/exception sample). Meaning/negation/role edits not approved verbatim -> targeted preview QA (1 word can invert meaning; never exempt by 15/20-line counts): `patch apply-reader --check-only` vs source, retentions, exceptions, scope, post-edit diff.

## Section `W6 & Knowledge` · Reusable Rules (No Default Delta)

- Exempt no-change/simple notes matching user wording. Consequential reusable rule: Main checks hits -> 1 pass by message; intentional drafts allowed; unresolved stays unwritten; no ceremonial close block; never edits Core. Diffs of `CANON_STYLE.md`, `DOMAIN_ERRORS_AND_LORE.md`, profile, exceptions, `patch term --check-only`; CAST old/new via `patch relation --check-only` (`preview_omitted` -> compare CAST & payload by ID); root cause, scene, counterexample, missed lessons; verify writes & next occurrence.

## Section `Upgrade` · Upgrade & Data Migration

- Pure Core/mechanical config cleanup (backup + diff) -> machine checks; interpretive knowledge restructuring -> 1 read-only pass comparing backup, exceptions, real packet: (1) Changed ID/name/variant/sense/`uses`/voice/lock/exception/address; preserve `SOURCE`/`RAW0`/Reader/history/posted; config without private leaks. (2) Omissions, duplication, layer placement at any size. (3) Dangling IDs, stale names, shared targets, role shifts, unnamed-scene pins; mark sampled areas. (4) Scoped `diagnose --json` (old/new); open work -> slices, projection, Direct (`w3-next --check-only` insufficient); never reopen closed batches. (5) Main fixes & rechecks; keep backup until QA + confirm; report Core & data separately; withhold incomplete decisions.
