# Stage `W1` — Source Integrity, Hygiene, Chapter Map & Batch Lock (`JOB1_SOURCE`)

Mechanical scans need no craft reading. Before judging author notes, ruby, damaged glyphs or exclusions, read relevant guides and applicable source exceptions in Canon. Check `internal_chapter_duplication` against source. Never auto-cut or block W1 on that signal.

`W1` locks an uncorrupted, mapped source slice (`SOURCE_CLEAN.txt` + `CHAPTER_MAP.csv`) for the active batch. Configured novels enter `W1` directly; if `novels/<id>/NOVEL_PROFILE.json` is missing, route to [NEW.md](NEW.md).

- **QA & Continue Policy:** Clean `W1` needs no QA (`w1-source-auditor` on hard sources does not replace sign-off). **If source is clean, matches range, drops nothing, and both `W1+W2` were assigned, report concisely and proceed straight into [W2_TERMINOLOGY.md](W2_TERMINOLOGY.md); if only `W1` was assigned, stop there.**
- **Primary Command:** `python -B untw.py batch check-source --novel demo --batch C1_2 --source novels/demo/SOURCE/ORIGINAL/book.txt --build-map`
- **Master v1 -> v2:** Before resuming `W1` on v1, follow [UPGRADE.md](../../../UPGRADE.md) (ask once per novel if undecided); stop writes to a v2 novel missing `CAST_RELATIONS.json`.

---

## 1. Source Provenance, Formats & Hygiene Craft

- **Reuse Valid `NEW` Recon & Keep Originals Immutable:** Never modify `SOURCE/ORIGINAL/`, `SOURCE/WITNESSES/`, or a source bound to `RAW0`.
- **Supported Inputs & Hard Stops:** Convert `.epub`/`.docx` via `python -B untw.py batch convert-source` (external converter for `.pdf`). Halt immediately if PUA font obfuscation (`U+E000..U+F8FF`) triggers `PUA_OBFUSCATION_DETECTED` (exit `3`) and request a clean source. Use `probe-source` (summary default; `--full` for complete lists and boundary samples) on large sources.
- **Decoding, Layout & Defect Inspection:**
  - Honor frozen decoding/normalization (`CRLF`/`LF`, `trailing_eol`, `zero_blank_lines`, `compact`, `preserve` — never hardcode LF joins or unauthorized blank lines). Check intended layout before fixing working text; preserve original bytes, verse, meaningful indentation, and deliberate line breaks.
  - Inspect replacement chars, OCR damage, glued headings, numbering, watermarks, author notes, layered text, punctuation, and scene dividers against raw lines and source preset. Even clean decoding can hide inserted digits/hyphens, missing units/symbols, damaged emoticons, split names, or trailing junk — read both sides and check `DOMAIN_ERRORS_AND_LORE.md` against scene and exceptions before sign-off so real numbers survive cleanup. Preserve genuine questions, codes, versions, memes, emoticons, wordplay, and deliberate masking.
- **Two-Phase Hygiene (`clean-source` — Standalone `/clean-source`):**
  1. `python -B untw.py batch --json clean-source --novel <id> --source <file> --dry-run` evaluates **raw pre-normalization lines before stripping** against frozen `effective_config.hygiene_patterns`, shows exact changed/removed lines, protects 2-in-1 chapters (`starts_with_heading`), preserves intentional blank lines/typography, and halts fail-closed on `> 3%` non-whitelist drop (`RETENTION_DROP_EXCEEDED`, exit `3`).
  2. After user approval of unresolved drops (re-preview if anything changed), run `python -B untw.py batch --json clean-source --novel <id> --source <file> --apply --plan-sha <64-hex>` to write strictly to `novels/<id>/SOURCE/CORRECTED/`. End standalone requests after verifying the corrected copy; preserve originals, witnesses, locks, and boundaries.
- **Context-First Boundary & Heading Judgment (Never Delete by Frequency Alone):** Check the source guide for notices, breaks and afterwords even on numbered headings. Compare both sides before separating them. Keep side stories, unusual phrasing and intentional wordplay. Pass uncertain locations to W2.
  - Read **both sides** of every suspect heading, split, or boundary; show ~**5 trailing lines before a suspect volume break** and continuation after so Main distinguishes author notes from body prose per novel policy (never promise regex auto-decides, never auto-trim).
  - Check exact IDs (even disjoint selections), first/last headings, gaps, VIP stubs, ruby, breaks, and `POSTED_CLEAN_GUARD` per edition (exclude posted chapters only when requested). Remove junk scraper echoes (e.g., repeated headings with differing punctuation), but **keep** body prose, dialogue, deliberate mid-chapter breaks (e.g., 122 regex hits = 120 real headings + intentional break), spoken vs thought (`ko` `"..."` vs `'...'`), dual-meaning ruby (`ja -> en` `｜怪物《ともだち》`), intentional blank lines, and author notes per profile. Never strip digits globally or rewrite deliberate fragments.

---

## 2. Witness Comparison, `TITLE_ONLY`/`BODY_MISSING` & Doubts

- **Consult `SOURCE/WITNESSES/` Only When Needed:** Open witnesses ONLY for missing text, suspected OCR, conflicting numerals/order, or consequential edition diffs. Align by `>= 2` independent scene cues (speakers, actions, dialogue — never line numbers/scrape order); shared anomalies != author error. Restore only verified spans from the right edition, avoiding anti-copy noise. Save a permitted witness once under a new name in `SOURCE/WITNESSES/` (or reuse existing), log origin/edition/chapter/passage in handoff, and never edit, auto-delete, or translate two fallback editions in parallel.
- **`TITLE_ONLY` vs `BODY_MISSING`:** Distinguish verified heading-only chapters (`--title-only` only when confirmed) from VIP stubs, blocked pages, or stripped bodies via **scene context, witness check, and user confirmation** — never character-count ratios or synthetic receipts.
- **Heading Discrepancies With Intact Body:** For missing, prefixed, misnumbered, or duplicate headings, separate printed number from chapter key; match work, author, edition, and adjacent chapters (TOC confirms only title). Resolve duplicate keys on an evidenced working copy before rebuilding the map; never force CSV edits or renumber for neatness.
- **Carry Real Uncertainty Forward:** Log chapter, short source anchor, and translation consequence; separate intentional fragments from missing text. When asking the user for help, provide chapter title/number, ~%, suspect text + 1 sentence each side, and a brief gloss — requesting only the needed excerpt.

---

## 3. Execution Sequence & Single `W1` Gate

1. **Start Batch:** `python -B untw.py batch start --novel <id> --range <expr>` (verify requested range and both boundaries against source, including on resume; no `--session`, QA, or `bridge-guard` gate).
2. **Slice & Check Source:**
   - Sub-range of a multi-batch master (e.g., chapters 110–263 of a full volume): slice first via `python -B untw.py batch split-source --source <master_file> --novel <id> --range <expr> --out <staging_file>`.
   - Run a single `python -B untw.py batch check-source --novel <id> --batch <id> --source <file> --build-map [--exclude-chapters "<expr>" --reason "<reason>"]` when eligible (e.g., chapters 1 & 3: `batch start --novel ID --range 1-3` -> `batch check-source --novel ID --batch BID --source FILE --build-map --exclude-chapters 2 --reason "Outside requested scope"`).
3. **Post-Write Check & Sizing:** Inspect written `SOURCE_CLEAN.txt` and `CHAPTER_MAP.csv` on disk (exact selection, order, dialogue/prose, dividers, author notes, transitions, profile compliance). Pass both sides of disputed boundaries if delegating to `w1-source-auditor`. Size `W2`/`W3` from real stats (`min/median/p90/max`, mixed lengths, hard passages).
4. **Single `W1` Gate:** Report sources checked, cleaned/dropped/preserved items with before/after examples, chapter count, typical/long lengths, `TITLE_ONLY`/`BODY_MISSING`, doubts, choices, and next plan.
   - **Clean source, matched range, zero drops, and `W1+W2` assigned:** report concisely and continue straight into [W2_TERMINOLOGY.md](W2_TERMINOLOGY.md). W1-only stops and offers to check names/address.
   - **Unresolved drops, `BODY_MISSING`, bad boundaries, duplicates, or edition conflicts:** wait for user sign-off on those points — never split technical checks or witness choice into a second gate.
