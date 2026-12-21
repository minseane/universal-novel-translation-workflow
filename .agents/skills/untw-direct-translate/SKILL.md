---
name: untw-direct-translate
description: Coordinate UNTW W3 translation — Lane A external return intake and Lane B Direct (agent_direct) chunked translation via w3-next, single role w3-chunk-translator, scoped reissue, and merge.
license: AGPL-3.0-only
---

# `untw-direct-translate`

Follow `core/workflow/stages/W3_DIRECT_TRANSLATION.md` and `core/workflow/subagents/w3-chunk-translator.md`:

1. **Respect Active Lane:** For returned Lane A external translations, preserve verified data, validate ordering/range/completeness, and lock via `integrity intake-raw0 --raw0 F` (do not retranslate under Lane B). For Lane B (`agent_direct`), run single worker role `w3-chunk-translator` with chunking integrated into `batch w3-next --chunk-id ID --chapters ... [--lines START END] [--sample-guidance F] [--direct] [--reissue]` (produces `input.md`, `brief`, and dedicated output paths; no separate `w3-plan`).
2. **Sample Calibration & Real Continuity Tails:** Use one translator for the first five chapters of each Direct batch (all if shorter). Wait for feedback and approval unless the user explicitly requests straight-through translation. After approval, feed the locked decision and revised sample excerpt into later chunks via `--sample-guidance F`, reusing the calibrated translator while continuity stays clear. Supply real immediately preceding tails from the latest available Reader or the explicitly supplied excerpt without `min(3)` caps or `continuity_pin` noise.
3. **Resume First, Scoped Rework & Zero Bureaucracy:** On interruption, run read-only `batch resume` and check live sessions -> transcripts -> disk outputs before `--reissue`. Never cascade metadata invalidation across unaffected downstream chunks; block stale output only on the reissued chunk. Validate via `integrity validate-w3-chunk --chunk-id ID --output F [--newterms TSV]` and record once via `batch w3-record --chunk-id ID --output F [--newterms TSV]` (never record before output exists; no empty TSV, translator ID, contamination flag, or proof file required).
4. **Merge & Hand Off to Independent `W4`:** Run `integrity merge-w3-direct`, treating structural alerts as signals to open the prose and distinguishing genuine term drift from valid polysemy. Lock merged output via `integrity intake-raw0 --raw0 F`. In a fresh W4 session use batch begin-w4, then radar scan --draft before review (never self-grade in the same context).

Follow W3 handoff checks for title style, seams and provisional terms.
