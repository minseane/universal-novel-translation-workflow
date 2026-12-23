---
name: untw-reader-qa
description: Execute UNTW W4 bilingual semantic QA with integrated target-reader readability checks, Independent QA Option A on real baseline-to-candidate diffs and consequential KEEPs, Source-First Anchor Break, Protected Choices, and W5 review.
license: AGPL-3.0-only
---

In window.json each integer in terms points into shared_terms in the same file, starting at zero. Read entries in chapter order. The same lookup applies to independent.json.

# `untw-reader-qa`

For accepted Reader edits open core/workflow/stages/W5_CORRECTION_EXPORT.md. Use W4 scene reading on affected passages without restarting the W4 workflow.

Follow `core/workflow/stages/W4_READER_QA.md`:
1. Start W4 in a fresh session. Inspect `batch resume` and use `batch begin-w4` on CURRENT or the first RAW0. Work on staging/W4.txt. Use `radar scan` and `batch slice-window --mode w4-semantic --chapters RANGE --out-dir NEW [--radar FILE]` to read window.json.
2. Read 100% of `SOURCE` ↔ target in scope, including chapters with zero edits, using the shared W4/W5 scene-first editing method and integrated target-reader craft (flow/cadence, narration vs. speculation, nonsensical/contradictory compounds, homophone collisions, opaque un-glossed calques — **never run or restore a separate `w4-blind-reader` mode**). Apply `Source-First Anchor Break`, speaker/group/listener relational checks, `Protected Choices`, `❓`, and `Zero Blind Replace All`. Dispatch `w4-failure-family-hunter` on demand from recurring patterns (no 4 mandatory passes); apply edits via `patch apply-reader --draft` with exact locus, neighboring lines for repeated lines, and clean blank/junk line handling.
3. Run Independent QA Option A via `batch.py build-review-pkg` directly from baseline vs. candidate deliverable + scope + neutrally handed-over consequential `KEEP`s (full-sentence `before`/`after`; no `--items`-only requirement; no topology/band/QA2/reviewer-quota/per-ID `PASS` boilerplate; full mechanical edit groups + deep semantic review without regex dropping; true clean-context reviewer independence; never relabel self-checks as independent). Re-check only newly changed passages and related families on follow-up edits.
4. Show consequential decisions and wait for the reader to accept the full reviewed result. Use `batch accept-w4 --accept SHA256` on that exact draft and recheck CURRENT. Keep export, upload and publication within their own authority.

**Inline notes.** Check each `[[note: explanation]]` against `SOURCE` and its anchor in context. Flag missing, ambiguous, or duplicated references and malformed delimiters. Preserve intentional source-language quotations inside notes. Send approved corrections to `untw-file-integrity`. Reader QA never submits a remote change.


Start fresh. Read each target scene then its full source. Reconstruct sequence source-first for omissions and reordering. Follow a change of addressee to the reply. Check who participates in the specific action, including counterexamples. A previously accepted Reader stays readable during review.

Independent reads all assigned read_part_*.md in order, opening independent.json if incomplete or suspect. Cover actual integrated edits and consequential KEEP decisions even inside changed lines. --keep takes a UTF-8 file containing e.g. [{"chapter_id":1,"line":4}] with 1-based physical lines in the full draft. Python retrieves text. Withhold editorial rationale. Any significant late change, including Main's response to feedback, goes back to an independent reader with source, scene, affected KEEPs and related occurrences. Recheck that scope only. Keep the draft if independent review is unavailable. Replace Reader only after sign-off on the reviewed text.

Use the integrated w4-native window before Independent per W4. Main reads the stage once. Reviewers open their role, packet and relevant context only.

Before export after corrections, check remaining family hits per W5.
