# Stage `W5` — Multi-Turn Corrections, Scoped Export & Fast Hako

Independent QA · `core/workflow/subagents/independent-qa-reviewer.md` (mid-tier High, W5/W6 as needed). Send consequential reusable knowledge diffs to W6 QA before writing. After W4 sign-off deliver requested Reader and exports (delivery alone never closes a batch; skip W5 if no edits/exports remain, always review W6 before closing).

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
6. **W5 Preview QA:** Pure exports, narrow literal fixes, and unambiguous bulk replaces (with context radar, post-patch check, positive/exception samples) skip QA. Meaning, polarity, negation, or role changes not literally pre-approved need preview QA on affected spots (even 1 word can invert meaning; never exempt by 15/20-line counts). Re-export changed Readers. Ask for `--full-output` up front for complete JSON.

## Scoped & Cross-Batch Re-Export (`export.py w5-export`)

Check visible editorial markers before Reader writes, previews and Hako submissions including notes. A verified Docs preview needs no TXT copy.
```text
python -B untw.py export w5-export --novel Demo --batch C1_3 --chapters 1,3 --publish-only --publish-format plain_txt --note-mode keep --out-dir novels/Demo/batches/C1_3/exports/selected
```

- Supports novel-level `--chapters` or `--publish-range` spanning batches and single-batch export, checking edition, missing/duplicate chapters, holds, and content conflicts before writing; blocks clear editorial/OCR markers in exported text (incl. standalone `--reader-file`). Use `--use-publish-index` only for confirmed 1-to-1 display labels in this edition, never to merge/split (internal IDs stay canonical).
- After Reader edits, regenerate affected exports from live bytes (incl. manual edits) into a new directory/ZIP; a prior deferral grants no permission. For export-only requests run `w5-export` directly and inspect order and prose.
- Formats: `plain_txt`, `markdown`, `epub`, and `custom` templates (`--publish-format custom --custom-template <file.json>`, never silently substituting defaults; for 20-chapter manual Hako TXT splits use `split_mode="every_n_chapters"`, `split_chapters=20`, and target `chapter_header_template`/`chapter_header_no_title_template` — image-free, no extra CLI flag), `--author-notes keep|strip`, `--note-mode`, and `--out-zip`. For Google Docs reading copies, follow [Saved Skill](../../../docs/GEMINI_TASK_USER_SKILL.md) with selected Reader, chapters, and notes; exclude links and `.gdoc` from bundles and send the verified link.
- **Author Notes, Inline Notes & Profanity:** `Reader` keeps full content. Publishing exports **keep author notes by default**, stripping only when enabled by `author_note_policy`. Never blindly truncate from the first horizontal rule to chapter end — identify genuine author-note blocks while preserving mid-chapter scene breaks and following prose (keep ambiguous dividers and flag). Separate author notes from translator inline notes (`inline_notes.py` / `[[note: ...]]`). Inspect `explicit_profanity_hits` in context; honor chosen intensity/masking/euphemisms, disclose platform risks, never silently censor export-only files.
- **Verification:** Use `verified_readback` for file/ZIP checks; inspect flagged passages and sample new layouts (headings, boundaries, scene breaks, notes, TOC, RTL, ruby). Reconcile interruptions before retrying; report only verified outputs.

## Optional Fast Hako (`publishers/hako.py`) — Four Commands, One Ledger

Optional for Vietnamese-target publishing only (never changes defaults for other pairs). Content approval, Drive saving, and remote publishing are distinct scopes (one clear instruction may authorize all three). When target, range, and scope are clear, run directly with `--apply` — no per-packet approval loop; ask only when preview is requested, scope (Hako-only vs Reader+Hako) is unclear, or anchors/IDs collide.

> **Hako URL UX:** Always ask for the **Hako story page link**. Accept public links (`/truyen/...`, `/ai-dich/...`, `/sang-tac/...`) and management links (`/action/series/{id}/manage`, extracting series ID and inferring public section from same-page chapter links with no extra GET).

Uses **4 commands** (`publish map`, `publish push`, `publish edit`, `publish admin`) and **1 ledger** (`novels/<ID>/publish/hako_ledger.json`, soft-reading v1/unknown/pending/deleted; no writes to `last_remote_edits`, `admin_runs`, `remote_deltas`). Legacy `manage`, `sync`, `inspect`, `plan-delete`, `undo`, `export-bundle`, `verify-bundle` are retired.

| Command | Standard syntax | Behavior |
|---|---|---|
| **`publish map`** | `python -B untw.py publish map --novel N --series URL [--chapters EXPR] [--apply]` | Read volume/chapter list (host, public section vs admin category), match ledger by site/series/category/book/ID/publish index/NFC title/order. Preview default; `--apply` writes mappings (`--chapters` binds). Isolate duplicates, resets, extras, ID conflicts. |
| **`publish push`** | `python -B untw.py publish push --novel N --series URL --chapters 150-169 --book ID --file PATH [--apply]` | Accept Reader/PUBLISH or Hako TXT (`*** `). Batch **1–20 plain-text chapters** (`<=5,000,000` B incl. headers/separators/LF) per volume (`--books '{"151":"82"}'` for overrides). Close batch before HTML, image, note, or `***`-leading body lines, create singly at `/action/chapter/store`, then resume. Auto-resolve images below; never auto-create volumes or alter prose to force batching. |
| **`publish edit`** | `python -B untw.py publish edit --novel N --series URL (--id ID --before TEXT --after TEXT [--replace-all] \| --edits-file JSON) [--apply]` | Read editor once per chapter, patch in place on **live remote baseline**, keeping untouched bytes intact; NOOP skips POST. Use `--replace-all` for multiple matches in one chapter or `--edits-file` (JSON list across chapters in 1 session, `1 GET + 1 POST`/chapter) for bulk sync. Locks `<img>` and note-anchor sequences by default; image changes need `--allow-image-change`. Never dump full local Reader to web. Preview samples real protected spans across chained edits, showing context, repetition and omitted hits without extra HTTP. |
| **`publish admin`** | `python -B untw.py publish admin doctor` · `python -B untw.py publish admin delete --novel N --series URL --id ID [--apply]` *(plus book create/rename/empty delete, move, order, notes ≤500 chars)* | `doctor` checks local config (`"imgbb_configured": true/false`, no network). Check exact IDs/permutations on reorder; preserve non-empty `download` on rename; notes need `chapter_id` and `note_id` (detach anchor before delete). Distinguish pending moderator deletion from confirmed removal. |

### HTTP Pacing, Reconciliation & Correctness
- **Budget & post-check:** Push uses `2(B+C)+2` requests (edited known-ID chapters: `2n`). Post-verification reads manage immediately, waiting 2/3/5s only if newly pushed chapters are missing (`<=1` TOC read/step); reconciles full group against `pending` + `prior_ids` before commit, halts on conflict, keeps missing `pending` for `publish map`, never replays POST.
- **Pacing & `Retry-After`:** `pacing: adaptive` default (monotonic, re-anchor on expiry, `remaining` rise or `limit` change, prefers real `reset`, preserves `fixed`). Retries `GET 429` at most once on valid `Retry-After <=120`s (`>120`s reports resume time; never truncate to 120s or hold write lock while waiting).
- **No blind POST retry & safety:** Mark pending intent atomically before POST; on disconnect/timeout reconcile via `publish map`/target read before resuming. Distinguish submitted, action confirmed, ID mapped, content verified; repost only after verified deletion and explicit request. Detect same-site login redirects (`HAKO_AUTH`) before HTTP 200; escape new prose once (preserving entities/tags); verify note-anchor and `<img>` sequences on every edit branch.
- **Single-chapter manual paste:** Only when requested for Hako's body field, omit the title and use one line break between prose paragraphs (no extra blank lines); keep deliberate layouts and batch exports unchanged.

### Illustrated Chapters & ImgBB (`push` / `edit`)

On explicit image publish requests, `publish push` resolves URLs automatically (no per-image re-prompts; image-only or preview requests never upload or touch ledger):

1. **Reuse existing URLs first:**
   - (a) Direct HTTPS URLs already pasted, in HTML, or supplied files (incl. `LINK_ANH_IMGBB*.txt`, R2, other hosts) — reuse exact URL, no re-upload, no key.
   - (b) `"image_urls"` in `novels/<ID>/publish/hako_ledger.json` by **SHA-256** of exact bytes (`{ "<sha256>": { "url": "https://i.ibb.co/...", "file": "assets/...", "uploaded_at": "..." } }`): same bytes under new name reuse URL; changed bytes re-check.
   - (c) Uncached local files in `novels/<ID>/assets/` upload via `urllib.request` + `base64` (`POST https://api.imgbb.com/1/upload`, separate from Hako cookies/session; `key` and `image` in **POST body only**, never in URL, CLI, stdout/stderr, tracebacks, logs, ledger, releases). Persist each valid URL atomically under lock.
2. **Key lookup & 2-step setup:** Check `IMGBB_API_KEY`, then `user_config/hako_config.json["imgbb_api_key"]`; keep `_FORBIDDEN_SECRET_KEYS` for Hako credentials. Text-only books, direct links, cached URLs, previews, and text-only edits never ask for a key.
   - On `IMGBB_KEY_MISSING`, show:
     > “1. Sign in to [ImgBB](https://imgbb.com). 2. Open the [API page](https://api.imgbb.com) and click **Get API key**. You can paste the key in this private chat so I can save it and continue posting, or upload the images yourself and send the direct links.”
   - Prefer host secret-input field if available; never force manual JSON editing or re-sending an existing key. To save, merge only `imgbb_api_key` into original JSON via `_common.atomic_write_json` and verify privately (preserve file on error). Reply only **“ImgBB key saved”** — never echo key or config.
3. **Image anchors (incl. first/last insertion) & upload errors:**
   - `push --images`: `{"150":[{"source":"assets/page.jpg","after":"Last line.","before":"Next line"}]}`. `edit` insert: `--allow-image-change --image SOURCE --left "Last line." --right "Next line"` (replace: `--replace-url OLD_URL`).
   - **Between paragraphs:** `after`/`--left` matches end of previous paragraph and `before`/`--right` matches start of next paragraph. **Start of chapter (before first paragraph):** empty `after` (`""` / `--left=""`) with `before`/`--right` matching the exact first-paragraph boundary. **End of chapter (after last paragraph):** `after`/`--left` matching the exact last-paragraph boundary with empty `before` (`""` / `--right=""`). Never both empty; verify count, order, and anchors before posting, asking only about missing/ambiguous anchors.
   - On `IMGBB_UPLOAD_FAILED`, name missing chapter and image and offer manual link upload — never confuse network errors with missing key or publish missing images. Internal `/action/chapter/batch-store` rejects `<img>` (not a CLI command); illustrated chapters create singly at `/action/chapter/store` with `<img src="...">` escaped once.
4. **W5 boundary & fallbacks:** Only publisher inserts `<img>`; `export.py`, `Reader_CURRENT.txt`, and `w5-export` (EPUB, TXT, Hako TXT 20-ch split) stay image-free. Use [untw-asset-localization](../../../.agents/skills/untw-asset-localization/SKILL.md) or [untw-scene-illustrator](../../../.agents/skills/untw-scene-illustrator/SKILL.md) for artwork. Keep manual ImgBB upload and web edits as fallbacks. Distinguish user-reported fixes from placement verified by reading Hako back.

## Finish & Continuity

Explain up front which copies change, why they may differ, and why the site may wait. Work serially by volume; review prose before posting and compare remote readback (titles, images, notes) with approved text. Report delivery, semantic coverage, local differences, and unresolved items separately.

After patching and before `w5-export`, run one `radar sweep-family` per batch with `--regex` and one `--pattern` per family using script-appropriate boundaries (never Latin `\b` on unspaced scripts); inspect every hit via fresh `--out` in staging (incl. sentence starts and exceptions) and report only out-of-scope findings. Preserve `exports_dir` per [CLI_INTERFACE.md](../helpers/CLI_INTERFACE.md). Small edits and TXT/Hako/EPUB re-exports on v1 use the approved snapshot directly without migration/CAST prompts. Consult W2 on polysemous terms and return to the sentence. Offer reusable lessons for W6. Verify Drive ID before linking. For paste-ready TXT check ambiguous stars, quotes, and code against Reader (keep meaningful symbols); for exact characters supply the verified original reading copy.
