# Stage `W1` — Source Integrity, Hygiene, Chapter Map & Batch Lock (`JOB1_SOURCE`)

For example, for chapters 110–263 of a complete volume, isolate that range with `split-source`, preview with `check-source`, then use `--build-map` on that selection.

Check exact IDs even for disjoint selections, body, order and both sides of boundaries. check-source previews only. Use --build-map to write the actual batch. Present W1 for approval even when clean. Preserve the source bound to RAW0. Before sign-off Main checks known source defects in DOMAIN_ERRORS_AND_LORE.md against the scene and exceptions, even without an auditor, so real numbers survive cleanup.

Compare both sides of suspect headings, VIP stubs, ruby, breaks and author notes. Use --title-only only for verified heading-only chapters. --build-map writes the map with the checked source. Confirm the actual selection on disk. Report and wait for W1 approval even for clean input, then continue into W2.

`python -B untw.py batch check-source --novel demo --batch C1_2 --source novels/demo/SOURCE/ORIGINAL/book.txt --build-map`

`W1` locks an uncorrupted, accurately mapped source slice for the active batch. Configured novels enter `W1` directly without repeating `NEW`; if `novels/<id>/NOVEL_PROFILE.json` is missing, route to `NEW`.

---

## 1. Source Provenance, Formats & Hygiene Craft

- **Reuse Valid `NEW` Findings & Keep Originals Immutable:** Carry forward still-valid source recon from `NEW`. NEVER modify `SOURCE/ORIGINAL/` or `SOURCE/WITNESSES/`.
- **Supported Inputs & Hard Stops:** Convert `.epub`/`.docx` via `python -B untw.py batch convert-source` (use an optional external converter for `.pdf`). Stop immediately if PUA font obfuscation (`U+E000..U+F8FF`) triggers `PUA_OBFUSCATION_DETECTED` (exit `3`) and request a clean source.
- **What to Inspect Before Accepting Source Text:**
  - Use the frozen decoding order and normalization settings. Investigate replacement characters or damaged marks before accepting the source.
  - Inspect line endings, OCR damage, glued headings, numbering, watermarks, author notes, layered text, indentation, punctuation and scene dividers against the raw lines and source preset.
- **Two-Phase Hygiene (`clean-source` — Also Callable Standalone via `clean-source`):**
  1. `python -B untw.py batch --json clean-source --novel <id> --source <file> --dry-run` — evaluates **raw pre-normalization lines before stripping** against frozen `effective_config.hygiene_patterns`, surfaces exact changed/removed lines, protects 2-in-1 chapters (`starts_with_heading`), preserves intentional blank lines and profile typography, and halts fail-closed on `> 3%` non-whitelist drop (`RETENTION_DROP_EXCEEDED`, exit `3`).
   2. Obtain user approval of the exact preview. Use its `plan_sha256` for that same source and frozen profile. If anything changed, preview again. `python -B untw.py batch --json clean-source --novel <id> --source <file> --apply --plan-sha <64-hex>` — writes cleaned output strictly to `novels/<id>/SOURCE/CORRECTED/`. End a standalone request after checking the corrected copy. Preserve originals, witnesses, intentional locks and chapter boundaries.
- **Context-First Boundary & Heading Judgment (NEVER Delete by Frequency Alone):**
  - Read **both sides** of every suspicious boundary, split, or heading candidate.
  - Compare the actual first and last headings and every gap against this novel's parser. Watch for a site printing chapter number + title twice with differing punctuation, a title glued to the preceding line, or body prose resembling a heading.
  - When a repeated heading is a scraper/site artifact, remove the junk echo. When the exact same text appears inside dialogue, narration, a deliberate mid-chapter break, or part of a title (e.g., 122 regex hits producing 120 real headings plus an intentional break inside a chapter), **keep it**.
  - Preserve meaningful punctuation, spoken vs thought boundaries (`ko` `"..."` vs `'...'`), dual-meaning ruby (`ja -> en` `｜怪物《ともだち》`), intentional blank lines, and author notes per profile. Never globally strip digits or rewrite broken sentences that may be deliberate.

---

## 2. Targeted Witness Comparison & Carrying Doubts Forward

- **Consult Secondary Sources Only When Needed:** Open `SOURCE/WITNESSES/` ONLY when the primary source shows missing text, suspected OCR errors, conflicting numerals/order, or consequential edition differences. Align by at least two independent scene cues (speakers, actions, dialogue), never line numbers or scrape order. Shared anomalies do not prove author error. Restore only the verified span from the right edition. Avoid copying whole sentences from pages with anti-copy noise.
- **No Auto-Deletion or Parallel Fallback Translation:** Never delete a witness file automatically and never translate two fallback editions in parallel.
- **Real `TITLE_ONLY` vs Blocked Page / `BODY_MISSING`:** Distinguish a genuinely title-only chapter from a VIP anti-theft stub, blocked scraper page, or stripped body using **scene context, witness comparison, and user confirmation** — NEVER certify completeness by character-count ratio or a synthetic receipt.
- With an intact body and a missing, prefixed, misnumbered or duplicate heading, distinguish the printed number from the chapter key. Match work, author, edition and adjacent chapters. A contents list confirms only a title. Preserve originals. Resolve duplicate keys on an evidenced working copy before rebuilding the map. Never force CSV edits or renumber for neatness.
- **Carry real uncertainty forward.** Give the chapter, short source anchor and consequence for translation. Separate an intentional fragment from missing text. When asking for help, give the chapter title or number, approximate percentage if known, the suspect text and one actual sentence on either side when available. Briefly explain the meaning in the reader’s language and request only the needed excerpt.

---

## 3. Execution Sequence

1. **Start Batch:**
   `python -B untw.py batch start --novel <id> --range <expr>`
   - Reserve the selected edition and range. Check the files in the new batch before handing it off.
   - *(No `--session` flag, no QA flag, and no `bridge-guard` license gate.)*
2. **Extract Exact Range & Check Source:**
   - When working from a multi-batch master file, slice the exact requested range first via `python -B untw.py batch split-source --source <master_file> --novel <id> --range <expr> --out <staging_file>` so `SOURCE_CLEAN.txt` covers only the locked interval.
   - Run `python -B untw.py batch check-source --novel <id> --batch <id> --source <file> --build-map [--exclude-chapters "<expr>" --reason "<reason>"]`.
- Verify the map and clean source from check-source --build-map.
3. **Post-Write Verification & Workload Sizing:**
   - Inspect the written `SOURCE_CLEAN.txt` against the requested range: verify exact chapter order, intact dialogue and body prose, scene dividers, author notes, transitions, and profile compliance.
   - If delegating multi-slice auditing to `w1-source-auditor`, always include **both sides** of every disputed boundary.
   - Internally use actual volume statistics, chapter-length distribution (`min/median/p90/max`, mixed-length chapters), and hard passages to size `W2`/`W3` work realistically.
4. **Commit Staged Chapter Map:**
- Verify the map and clean source from check-source --build-map.
   - No receipt or digest required; inspect the actual delta before/after commit.

---

## 4. Single `W1` Gate

Present one concise, substantive chat report covering:
- Which primary and witness sources were checked;
- What was cleaned, dropped, or intentionally preserved, with concrete before/after examples;
- Give chapter count and typical length. Point out unusually long chapters, intentional title-only entries and genuinely missing text in plain words.
- Explain any doubts, choices and how the next part will be translated.

**Always wait for explicit user sign-off on `W1`, even when the source is completely clean.** Do NOT split technical checks or primary/witness source choice into a second separate gate.

When another edition actually supplies or settles text, preserve the permitted witness once under a new name in SOURCE/WITNESSES/ or reuse the existing copy. Note its origin, edition, chapter and passage in the existing handoff. Never edit a saved witness.
For chapters 1 and 3 — batch start --novel ID --range 1-3 → batch check-source --novel ID --batch BID --source FILE --build-map --exclude-chapters 2 --reason "Outside requested scope".

Once the source is agreed, offer to check names and forms of address.

Even clean decoding can hide inserted digits or hyphens, missing units or symbols, damaged emoticons, split names or trailing junk. Read both sides and consult the source preset. Preserve genuine questions, codes, versions, memes, emoticons, wordplay and deliberate masking.

Verify the requested range and both boundaries against the source, including on resume.

Use probe-source --summary on large sources. Check the intended layout before fixing the working text and hashes. Preserve original bytes, verse, indentation with meaning and deliberate line breaks.
