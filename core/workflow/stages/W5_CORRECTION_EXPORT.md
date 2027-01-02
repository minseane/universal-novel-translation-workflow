# Stage `W5` — Multi-Turn Corrections, Scoped Export & Fast Hako

Pure export or posting needs no craft reading. Before changing meaning, wording, voice or address, Main and QA read relevant guide sections and current Canon.

Independent QA · `core/workflow/subagents/independent-qa-reviewer.md` (mid-tier High, W5/W6 as needed). Send consequential reusable knowledge diffs to W6 QA before writing. After W4 sign-off deliver requested Reader and exports (delivery alone never closes a batch; skip W5 if no edits/exports remain, always review W6 before closing). Read `must_read` and relevant `W3_HANDOFF.md` entries. Verify new readings at source before editing. For recurring errors or changed conventions run `radar sweep-family` and check exceptions, unchanged chapters and actual exports. A sample cannot establish coverage.

```text
python -B untw.py patch apply-reader --novel demo --chapter 1 --before "He nodded." --after "He shook his head."
```

## Start with the Request
Distinguish four requests before editing: **(1) change this line only** (leaves canon unchanged), **(2) fix this error family in the batch**, **(3) change the convention onward**, and **(4) format/export only** (leave `Reader` untouched; never force W4/W6 or prose edits; handle destination quotes/scene breaks in rendering). Separate translation errors, taste, canon revisions, and apparent source errors — inspect `SOURCE` on doubt, never reconstruct silently.

Work natively in source/target languages: formal narration may turn intimate in private dialogue; check speaker, represented group, listener inclusion, and agreement on register/plurality shifts. Preserve target script, diacritics, and punctuation; verify segmentation on unspaced scripts before substring edits.

## In-Place Multi-Turn Corrections

For a full terminology audit, start from glossary entries present in the source range plus relevant style rules, tracing variants both ways against each live Reader (user examples are starting points) via W4's scene method; report source gaps and separate out-of-scope findings.

1. **Shared Method & Live State:** Apply [W4_READER_QA.md](W4_READER_QA.md) directly to `Reader_CURRENT.txt` in the right edition without rescanning the whole batch. Read **latest disk bytes every turn** (never Turn 1's snapshot); later reads, edits, and exports use updated bytes immediately. Keep history and old exports intact — no per-edit copies, no moving/deleting old exports, no auto-Hako sync. Carry active decisions and locus across sessions.
2. **Locate Passages & Clarify Conflicts:** Locate the real passage and chapter from an approximate quote without making the user memorize chapters, checking `SOURCE`, voice, listener, glossary, and exceptions when meaning is affected. Clarify when similar loci imply different edits; if a request contradicts canon, explain briefly, recommend an option, and honor an informed user choice.
3. **Trace Families & Scope:** Search working Reader range bidirectionally across target variants, **both name/title orders** (e.g. `Title + Name` and `Name + Title`), and source phrasings (shared source roots can differ in rhythm/intent). Never blindly replace by phrase; keep unrelated names/senses intact; expand discovery only with evidence and edit only as authorized. Flag out-of-scope hits only for real related defects; track prior edits on the same line.
4. **Sync Conventions Immediately:** When a naming/term rule settles within authority, update project authority immediately, sweep compound/derived names, and reconcile active usage instead of waiting for W6. Local fixes end at the sentence — no per-turn journals.
5. **Tooling & Read -> Patch -> Verify:**
   - `patch apply-reader` (multi-line hunks, explicit targets, exact `before`, neighbors for repeated lines). Preview/write share post-merge checks and emit located signals: deleted hunk phrase, seam duplicate, residual variant, suspect number/unit/negation flip, layout/bracket mismatch, plus single-pass `batch_remaining_hits`/`remaining_in_batch` (no auto-edits).
   - `patch bulk-replace` only for unambiguous authorized transforms after full preview and exception review (honoring protected fixes and occurrence-scoped `NEGATIVE_KEEP`).
   - `radar sweep-family` (inline patterns or pattern file; concise screen output, save to staging as needed) and `batch glossary-query` (real-parser loci, neighbors, occurrence vs line counts, continuation cues on pagination).
   - **Order:** Patch -> reopen and recheck edited text, neighbors, counterexamples, scope, and effect **before** reporting counts/chapters. For canon revisions, show downstream impact and preserve prior editions/deliveries; do not force re-export on correction-only tasks.
6. **W5 Preview QA:** Pure export or posting, narrow literal fixes, and unambiguous bulk replaces (with context radar, post-patch check, positive/exception samples) skip QA. Meaning, polarity, negation, or role changes not literally pre-approved need preview QA on affected spots (even 1 word can invert meaning; never exempt by 15/20-line counts). Re-export changed Readers. Ask for `--full-output` up front for complete JSON.

## Scoped & Cross-Batch Re-Export (`export.py w5-export`)

Check visible editorial markers before Reader writes, previews and Hako submissions including notes. A verified Docs preview needs no TXT copy.
```text
python -B untw.py export w5-export --novel Demo --batch C1_3 --chapters 1,3 --publish-only --publish-format plain_txt --note-mode keep --out-dir novels/Demo/batches/C1_3/exports/selected
```

- Supports novel-level `--chapters` or `--publish-range` spanning batches and single-batch export, checking edition, missing/duplicate chapters, holds, and content conflicts before writing; blocks clear editorial/OCR markers in exported text (incl. standalone `--reader-file`). Use `--use-publish-index` only for confirmed 1-to-1 display labels in this edition, never to merge/split (internal IDs stay canonical).
- After Reader edits, regenerate affected exports from live bytes (incl. manual edits) into a new directory/ZIP; a prior deferral grants no permission. For export-only requests run `w5-export` directly and inspect order and prose.
- Formats: `plain_txt`, `markdown`, `epub`, `hako-txt` (use `--split-chapters 20` for image-free 20-chapter files), or `custom` (`--custom-template <file.json>` for other layouts, never silently substitute defaults), `--author-notes keep|strip`, `--note-mode`, and `--out-zip`. For Google Docs reading copies, follow [Saved Skill](../../../docs/GEMINI_TASK_USER_SKILL.md) with selected Reader, chapters, and notes; exclude links and `.gdoc` from bundles and send the verified link.
- **Author Notes, Inline Notes & Profanity:** `Reader` keeps full content. Publishing exports **keep author notes by default**, stripping only when enabled by `author_note_policy`. Never blindly truncate from the first horizontal rule to chapter end — identify genuine author-note blocks while preserving mid-chapter scene breaks and following prose (keep ambiguous dividers and flag). Separate author notes from translator inline notes (`inline_notes.py` / `[[note: ...]]`). Inspect `explicit_profanity_hits` in context; honor chosen intensity/masking/euphemisms, disclose platform risks, never silently censor export-only files.
- **Verification:** Use `verified_readback` for file/ZIP checks; inspect flagged passages and sample new layouts (headings, boundaries, scene breaks, notes, TOC, RTL, ruby). Reconcile interruptions before retrying; report only verified outputs.

## Optional Fast Hako (`publishers/hako.py`)

Optional for Vietnamese-target publishing only (never changes defaults for other pairs). Content approval, Drive saving, and remote publishing are distinct scopes (one clear instruction may authorize all three). For authorized remote writes with clear target and range, run directly with `--apply` — no per-packet approval loop; ask only when preview is requested, scope (Hako-only vs Reader+Hako) is unclear, or anchors/IDs collide.

### Hako Studio requests for Vietnamese publishing

Accept natural phrasing. Prepare a file or update the local index only. Do not change the Reader or post to Hako.
- **Pack chapters for me to post:** run `publish pack` for the chosen edition and range. Include available volume assignments, images and notes. Return the file for the posting tab and identify images still needed.
- **Make an edit package:** check the Reader and include only affected chapters in a JSON list matching `--edits-file`. Use one entry per unique `id` or unambiguous `chapter` with `edits` containing `before` and `after`. Disambiguate by context. Set `replace_all` only for all occurrences. Return the file for preview in the management tab without running `publish edit`.
- **Sync the chapter list:** run `publish map --import-inventory FILE` on the supplied list. Report matches, missing, ambiguous and unnumbered chapters. Absence does not prove deletion, and a match does not verify chapter text.

> **Hako URL UX:** Only if missing ask for the **Hako story page link**. Accept public links (`/truyen/...`, `/ai-dich/...`, `/sang-tac/...`) and management links (`/action/series/{id}/manage`, extracting series ID and inferring public section from same-page chapter links with no extra GET).

On PC, use `publish admin login` for the user to sign in only if needed. Ask for a link only when the story is unknown. `publish pull` downloads your own story only. Preview by default. `--apply` saves locally without POST or ledger writes. Repeat to resume, `--refresh` to refetch or `--rebuild` offline. Check missing chapters and notes before delivery.

On a new PC use an existing `novels/<ID>/` folder and supply the story link if no ledger exists. Pass the volume ID or link to `--book`. Preview `publish map` if you only know its position. Chapter images remain links. For EPUB via `pull` or `w5-export` use `--author NAME` and `--cover FILE` (PNG/JPEG in `novels/<ID>/assets/`).

In the body, `push` attaches `[[note: …]]` (1–500 characters, no nesting). After interruption, `publish map --apply` reconciles chapter IDs. Resume `publish push --apply` with unchanged input for unfinished chapters to check and attach `pending_notes`. If `HAKO_PENDING` persists, preserve the ledger, report the ID and check the editor. Never repeat an uncertain POST.

`--occurrence N` counts anchored matches from 1. Remove an exact boundary paragraph with `--before TEXT --after "" --drop-paragraph --edge first|last`. Allow absence with `--if-present`.

Only for troubleshooting, check settings with `publish admin doctor --json`. Only then compare `browser_profile_id` across workspaces. Never open, print or give `user_config/hako_config.json` to workers.

Post current Reader with `publish push --batch BID`. Use `--file` only on explicit request. Flag stale exports. Verify IDs and volumes on `/action/series/{id}/manage`. Check editor `<textarea>` with exactly one `html.unescape`. Public pages may hide or cache content.
- See [CLI_INTERFACE.md](../helpers/CLI_INTERFACE.md) for commands, bulk moves and pending groups. Never replay an uncertain POST. Use `publish map --release-missing` only for confirmed lost and wholly absent groups.
- Edit the current remote text in place. Preserve everything outside scope including images and notes. Review preview samples, repeats and omitted hits. Rename via `--edits-file` with `[{"id":"123","title":"Corrected chapter title"}]`.

### HTTP Pacing, Reconciliation & Correctness
Check each submitted chapter and reconcile the ledger before reporting success.
- **Pacing & `Retry-After`:** `pacing: adaptive` default (monotonic, re-anchor on expiry, `remaining` rise or `limit` change, prefers real `reset`, preserves `fixed`). Retries `GET 429` at most once on valid `Retry-After <=120`s (`>120`s reports resume time; never truncate to 120s or hold write lock while waiting).
- **No blind POST retry & safety:** Mark pending intent atomically before POST; on disconnect/timeout reconcile via `publish map`/target read before resuming. Distinguish submitted, action confirmed, ID mapped, content verified; repost only after verified deletion and explicit request. Detect same-site login redirects (`HAKO_AUTH`) before HTTP 200; escape new prose once (preserving entities/tags); verify note-anchor and `<img>` sequences on every edit branch.
- **Single-chapter manual paste:** Only when requested for Hako's body field, omit the title and use one line break between prose paragraphs (no extra blank lines); keep deliberate layouts and batch exports unchanged.

### Illustrated Chapters & ImgBB (`push` / `edit`)

On explicit image publish requests, `publish push` resolves URLs automatically (no per-image re-prompts; image-only or preview requests never upload or touch ledger):

Prefer supplied links, then the SHA-256 ledger cache. Upload only authorized uncached assets. See [CLI_INTERFACE.md](../helpers/CLI_INTERFACE.md) for resolution, privacy and key storage.

   - On `IMGBB_KEY_MISSING`, show:
     > “1. Sign in to [ImgBB](https://imgbb.com). 2. Open the [API page](https://api.imgbb.com) and click **Get API key**. You can paste the key in this private chat so I can save it and continue posting, or upload the images yourself and send the direct links.”
   - Use `save_imgbb_key` on request. Confirm storage without echoing the key.
**Image anchors and upload errors**
   - `push --images`: `{"150":[{"source":"assets/page.jpg","after":"Last line.","before":"Next line"}]}`. `edit` insert: `--image SOURCE --left "Last line." --right "Next line"` (replace: `--replace-url OLD_URL`).
   - Insert multiple images with `edit --id ID --images-file JSON`. Use the chapter number as the JSON key, as for `push --images`. The web ID goes only in `--id`. Verify the editor before claiming success.
   - **Between paragraphs:** `after`/`--left` matches end of previous paragraph and `before`/`--right` matches start of next paragraph. **Start of chapter (before first paragraph):** empty `after` (`""` / `--left=""`) with `before`/`--right` matching the exact first-paragraph boundary. **End of chapter (after last paragraph):** `after`/`--left` matching the exact last-paragraph boundary with empty `before` (`""` / `--right=""`). Never both empty; verify count, order, and anchors before posting, asking only about missing/ambiguous anchors.
   - On `IMGBB_UPLOAD_FAILED`, name missing chapter and image and offer manual link upload — never confuse network errors with missing key or publish missing images. Internal `/action/chapter/batch-store` rejects `<img>` (not a CLI command); illustrated chapters create singly at `/action/chapter/store` with `<img src="...">` escaped once.
**W5 boundary & fallbacks:** Only publisher inserts `<img>`; `export.py`, `Reader_CURRENT.txt`, and `w5-export` (EPUB, TXT, Hako TXT 20-ch split) do not embed illustrations in chapter text. Use [untw-asset-localization](../../../.agents/skills/untw-asset-localization/SKILL.md) or [untw-scene-illustrator](../../../.agents/skills/untw-scene-illustrator/SKILL.md) for artwork. Keep manual ImgBB upload and web edits as fallbacks. Distinguish user-reported fixes from placement verified by reading Hako back.

## Finish & Continuity

Explain up front which copies change, why they may differ, and why the site may wait. Work serially by volume; review prose before posting and compare remote readback (titles, images, notes) with approved text. Report delivery, semantic coverage, local differences, and unresolved items separately.

For export alone check edition, range and files. For a local fix check the scene and boundaries. Run `radar sweep-family` both ways for recurring errors or changed conventions. `--pattern` is literal unless `--regex` is set. Preserve `exports_dir` per [CLI_INTERFACE.md](../helpers/CLI_INTERFACE.md). Small edits and TXT/Hako/EPUB re-exports on v1 use the approved snapshot directly without migration/CAST prompts. Consult W2 on polysemous terms and return to the sentence. Offer reusable lessons for W6. Verify Drive ID before linking. For paste-ready TXT check ambiguous stars, quotes, and code against Reader (keep meaningful symbols); for exact characters supply the verified original reading copy.

Use existing preview QA even for one punctuation change if context determines meaning. Check the edited sentence and its neighbor. For Vietnamese Hako output, `format_hako_body` in `_common.py` separates nested marks and converts `***` to `* * *`. Check the Reader before flagging a change.
