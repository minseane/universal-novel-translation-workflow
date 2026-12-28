---
name: "independent-qa-reviewer"
description: "Read Shared + assigned section."
---
<!-- GENERATED FROM core/workflow/subagents/independent-qa-reviewer.md sha256=978ba265bf734afb8e533cbb9c22424586ac35983ffaa61f5a4d567d0170b222 -->

# `independent-qa-reviewer`

Read Shared + assigned section.

## Shared

- **Independence:** W2/W4/W6 **mid-tier High**, **1–3 concurrent peers** by load (no total-peer cap, no Lead; flagship only for extreme scenes/user request). Require source, neutral facts, locks, edition, scope, milestones, exact revision (`candidate_sha`/backup); authored/coached/shown verdicts (even in "neutral" fields) -> halt, request clean reviewer; never self-approve or edit files.
- **Zero-Shell (W4/W6) & Output:** Main runs helpers; W4/W6 read only and reply directly (shell-only host -> Main extracts). Writable: <=1 staging report + <=5-line summary; read-only: findings and gaps. Report scope, evidence, gaps, choices; no `PASS` ledger; clean = no material defect.
- **W4 Delta & Caps:** Pool edits via `--delta-from <sha>` using **latest fully built (non-partial, non-debug) candidate** (omit `--chapters`); 1 fresh blind peer/group, no recall/verdicts/rationale. **Pre-Gate:** 1 Full + <=1 fresh Delta (no 3rd; never review just to confirm QA). **Post-Gate:** 0 default if single-outcome scene-checked; <=1 fresh Delta for new meaning, role/milestone shift, multi-scene different senses, new prose, unread scope, or user request. Main resolves residual doubts from full scenes and never accepts on `PASS` with open doubts. No default W2/W6 Delta.
- **Knowledge (W2/W6/Upgrade):** Master, CAST, Canon, Domain (traps cite IDs); check source, aliases, B/C (`usage_note`), homonyms, both CAST directions/listener/`from_ch`-`through_ch` (`null`), locks, exceptions, no premature reveals; Canon >8 KiB reminds dedup only (never truncate). W2/W6 use ID slices with collisions and scenes. Expand on gaps.
- W2, W4 Full/Delta, W5 wording edits and W6 rule changes require relevant resolved craft guides and current Canon. Read the W6 diff too. W4 receives neutral paths from Main.

---

## Section `NEW / W1`

- NEW creation, takeover or foundation change requires one flagship reviewer (see NEW.md). Read the guides on names, address and layout. Independently open another early plot scene or short chapter before proposed Canon. Check for imported assumptions against this source. Clean W1 skips QA. Check source start/mid/end & format shifts (decoding, false headings, breaks, author notes, missing/duplicate); profile, languages, voice, locks, prefs, ID (`MASTER_GLOSSARY.json` v2, `CAST_RELATIONS.json` v1); takeover join/edition/relations. If both findings and verification lists are empty, readiness is unproven. A new CAST may be empty.

## Section `W2`

- 1 risk-based round (1–2 peers); exempt unchanged debt-free batches & verified unambiguous Branch A (0 collisions, no Master/CAST edits). Check full `(pack, qa_id, source)`, B/C, role/CAST cards, coordinates, old edits, new/changed CAST edges, uncertain names, `risky_old_hits`, secondary packs (machine catches ID mismatches; resolve disputed meanings pre-lock). Match write rows (removals, merges, conditions, aliases; target edits cite ID+source) vs `SOURCE`, `shared_terms`, `legacy_verify_ids` (even 0 new terms; ask Main to look up missing IDs by form), cross-pack source/target. Post-lock: Direct (`verify-w2-delivery`, `expired_scope_hits`, issued packs).

## Section `W3`

- No prose QA. Narrow user edits -> machine check; reusable rule -> Section `W6 & Knowledge`.

## Section `W4` · Before sign-off

- `build-review-pkg --json`: 1 fresh context/group, whole chapters (250 items/320k B; `oversized_chapter` solo). Match `candidate_sha`, `review_groups`, `required_chapters`. Read all `read_parts` in order. Delta compares the prior mark, the report compares baseline. Unchanged KEEP stays in the mark only unless reopened. For gaps, `sliced_chapters`, `[ESTIMATED SOURCE]`, open source/target/RAW0. Ask Main for lookup, `--full-scenes` or `--debug-json` (terms index `shared_terms` from 0). Check remarks against source. One group per family; Main handles `unassigned_remaining_in_batch`.
- Baseline vs draft: anchors, boundaries, inserts/deletes, shifted lines, mechanical edits (>=5 identical keep coords/exceptions). Deep-read full `FIX`/`KEEP` (even in changed lines): dropped speech vs break/wordplay, subjects, numbers/units, negation, modality, voice, plot, adjacent clauses, locks; **speaker -> group -> listener** through reply (allies may be excluded per target grammar). Clear editorial/OCR markers -> `NEEDS_FIX`; ambiguous tags -> check source (keep valid system boxes). 1-pass bidirectional family sweeps across scope (incl. unchanged) & `remaining_in_batch` (10-line samples != all); report baseline defects separately. Empty pack -> report no QA target, await sign-off.

## Section `W5`

- Exempt pure export or posting, narrow literal edits, unambiguous bulk fixes (radar + post-patch + positive/exception sample). Unapproved meaning/negation/role edits -> preview QA (1 word can invert meaning; never exempt by 15/20-line counts): `patch apply-reader --check-only` vs source, retentions, exceptions, scope, post-edit diff.

## Section `W6 & Knowledge`

- Exempt no-change/simple user-worded notes. Impactful reusable rule: Main checks bidirectional hits -> 1 pass by message with preview, warnings, IDs & source sentences (`CANON_STYLE.md`, `DOMAIN_ERRORS_AND_LORE.md`, profile, exceptions, `patch term --check-only`, CAST old/new via `patch relation --check-only`; `preview_omitted` -> compare by ID). Intentional drafts allowed; unresolved stays unwritten; no ceremonial close block; never edits Core. Check cause, scene, counterexample, both directions, milestones, missed lessons; verify writes & next occurrence.

## Section `Upgrade`

- Pure Core/mechanical config cleanup (backup + diff) -> machine checks; interpretive knowledge restructuring -> 1 read-only pass comparing backup, exceptions, real packet: (1) Changed ID/name/variant/sense/`uses`/voice/lock/exception/address; preserve `SOURCE`/`RAW0`/Reader/history/posted; config leak-free. (2) Omissions, duplication, layer placement. (3) Dangling IDs, stale names, shared targets, role shifts, unnamed-scene pins; mark sampled areas. (4) Scoped `diagnose --json`; open work -> slices, projection, Direct (`w3-next --check-only` insufficient); never reopen closed batches. (5) Keep backup until QA + confirm; report Core & data separately; withhold incomplete decisions.
