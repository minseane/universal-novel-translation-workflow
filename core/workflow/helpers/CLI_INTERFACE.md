# UNTW CLI Interface & Exit-Code Contract (`v1.5.0`)

batch probe-source --source FILE --novel ID --chapters 1,3 checks the profile before batch creation. check-source writes only with --build-map. radar sweep-family --side reader supports --regex --limit --offset. W5 --use-publish-index applies confirmed local display labels. Remote publish undo requires separate authority.

In PowerShell 5.1 prefer UTF-8 files and `--patch-file` where supported, or pipe a here-string to `python -X utf8 -B -`. Set `$OutputEncoding = [Text.UTF8Encoding]::new($false)` first in a non-UTF-8 child shell and check `$LASTEXITCODE` immediately after each native command.

Use `read_parts` first. Consult `window.json` only for gaps or suspected drift. Open as many assigned `read_parts` together as the host can return intact. Read in order and resume at any cutoff.

In window.json each integer in terms points into shared_terms in the same file, starting at zero. Read entries in chapter order.

All helpers live under `core/workflow/helpers/` and execute via **Python 3.11–3.15 stdlib only** (`0` third-party runtime dependencies). Internal workspace/novel/receipt paths enforce fail-closed containment (`check_input_path`), rejecting traversal (`..`), symlinks, UNC escapes, NTFS ADS, and cross-novel writes while allowing explicitly authorized user-external inputs (`allow_external=True` for external source files, custom templates, adoption scan folders, and W5 export targets).

## Root Launcher (`untw.py`)
`python -B untw.py <group> [args...]` (or installed wheel entrypoint `UNTW_ROOT=/path/to/workspace untw <group> [args...]`)
- Groups: `batch`, `integrity`, `patch`, `export`, `radar`, `diagnose`, `lint`, `bridges`, `--version`, `--help`.
- `python -B untw.py diagnose --json` inspects the workspace without changing project data.
- Validates `UNTW_ROOT` (or explicit `--workspace`/`--root`) and `core/WORKSPACE.json` schema fail-closed (`exit 2`, `SITE_PACKAGES_WORKSPACE_FORBIDDEN` / `INVALID_WORKSPACE`), pins the workspace root on `sys.path[0]`, sets `GIT_TERMINAL_PROMPT=0`, and warns softly on Windows when workspace path length exceeds `120` chars.
- **Wheel vs Workspace Contract:** Installing a locally built wheel exposes the `untw` CLI entrypoint and `core`/`tools` Python modules; `untw --help`, `untw --version`, and subcommand `--help` work anywhere, while operational commands require `UNTW_ROOT` or `--workspace` (`--root` for `lint`/`bridges`) pointing to a full workspace (`git clone` or extracted `source.zip`) and refuse to run inside Python `site-packages/`.

## Standard Exit Codes
- `0` — `OK / NOOP`
- `2` — `USAGE / SCHEMA_ERROR`
- `3` — `GATE_BLOCKED` (e.g. missing chapter body or unknown source encoding)
- `4` — `LOCK_BUSY` (non-blocking OS-local novel/system lock contention or upgrade recovery pending)
- `5` — `CONFLICT_OR_GUARD_VIOLATION` (e.g. changed text, ambiguous edits or protected spans)
- `6` — `IO_OR_ENCODING_ERROR`

---

## 1. `batch` (`core/workflow/helpers/batch.py`) *(group flags: `[--workspace <dir>] [--json] <subcmd>`)*

| Subcommand | Key Flags | Behavior |
|---|---|---|
| `init-novel` | `--novel --title --source-lang --target-lang --primary-genre --secondary-mixin --source-encoding --w3-lane --w3-adapter --publish-format --reader-format --source-input-format --custom-template-path --author-note-policy --ruby-policy --check-only --register-local [--pin-primary-source --primary-source-file <path>]` | Step 0 triage (`EXISTING_NOVEL_DISPATCH`), 1-time frozen `effective_config` seed into `NOVEL_PROFILE.json`, `MASTER_GLOSSARY.terms=[]`. Pinning copies the original into SOURCE/ORIGINAL and verifies SHA-256. Check-only leaves the workspace unchanged. |
| `preset-list` | `[--kind source_language\|target_language\|genre\|all]` | List the available distribution presets. Preserve earlier project decisions when selecting guidance. |
| `scan-adoption-inputs` | `--paths <file_or_dir ...>` | Pruned traversal detecting existing source, translation, and arbitrary `.json`/`.xml`/`.csv`/`.tsv` glossary/continuity files (`XXE`-safe, emitting `mapping_targets` strictly into `MASTER_GLOSSARY.json`, `CANON_STYLE.md`, and `DOMAIN_ERRORS_AND_LORE.md`), explicitly distinguishing unpublished translated drafts (`translated_draft_candidate`) from published chapters (`posted_chapters_candidate`). |
| `term-locus-delta` | `--novel --batch --old-pattern <p...> --candidate-pattern <p...> [--max-evidence <n>]` | Exact `(chapter, line, start_col, end_col)` equivalence & $O(N+M)$ line-indexed overlap comparison on `SOURCE_CLEAN.txt` (`safe_exact_equivalence`) for W2 alias/LinguaGacha audits. |
| `probe-source` | `--source [--novel --source-lang --source-encoding --known-sha] [--summary]` | Fallback decode, PUA ratio check, BOM/EOL report, SHA-gated `NEW\|RESUME\|DELIVER_ONLY`, stratified sampling checkpoint, plus honest `volume_stats` & `chapter_char_stats` (never conflating Han chars with words/tokens). |
| `convert-source` | `--input --out [--format --source-lang --source-encoding --ruby-policy --preview-scope --preview-limit]` | Dirty EPUB/DOCX/MD/TXT -> UTF-8 LF TXT; OPF spine + fallback, `<hr>`->`***`, `tategaki` strip, Ruby policies, LitRPG `<table>`, PUA hard stop (exit `3`). |
| `split-source` | `--source [--novel --source-lang --source-encoding] (--range <expr> --out <file> \| --out-dir <dir> [--chapters-per-part 100] [--max-part-mb 8.0]) [--check-only]` | Offline deterministic source splitter reusing `ChapterSpan` (0 batches opened, 0 authority writes, keeps `SOURCE/ORIGINAL/` immutable, preserves encoding/BOM/ordinal identity): extracts exact range before `check-source` OR splits into `100`-chapter / `8 MB` parts + `source_parts_manifest.json` with freshness `--check-only`/`NOOP`. Whole-book parts keep text before the first heading. A chapter range excludes it even when all numbers are selected. Check `excluded_preamble_bytes` and account for requested front matter separately through delivery. |
| `clean-source` | `--novel --source [--source-encoding --out --edition --dry-run --apply --plan-sha SHA]` | 2-phase hygiene using `effective_config.hygiene_patterns`, 2-in-1 guard, `>3%` retention red stop, `<= max_posted_ch` guard. |
| `glossary-query` | `--novel [--batch B] [--chapters EXPR] [--edition E] [--draft] [--history] [--offset N] [--query --text-file --category --scope <all\|global\|contextual> --limit --cursor --expected-authority-sha]` | Fail-closed paginated query (`total_matches`, `has_more`, `truncated`, `next_cursor` w/ `filter_fingerprint`, full `senses`/`witness`/`negative_guards`/`remark` without loading full JSON). |
| `estimate` | `--novel --source` | Estimate workload before selecting scenes. |
| `parse-range` | `--expr` | Canonicalizes range expression -> `C<start>_<end>`. |
| `pending-terms` | `--novel --batch --source-clean --out` | Extracts recurring unknown term candidates into batch staging (masks known `MASTER_GLOSSARY.json` terms longest-match first to eliminate ghost sub-fragments and filters Simplified/Traditional CJK stopwords). |
| `start` | `--novel --range [--edition --w3-lane --w3-adapter]` | Open a batch for this edition. For commands in this section that work on an existing batch, add `--novel N --batch B`. |
| `resume` | `--novel ID [--batch BID] [--verbose]` | Inspect real files, pending writes and chunks without recovering anything. Omit batch only for one unambiguous open batch. |
| `recover` | `--novel --intent` | Recover only the named interrupted write after checking scope and authority. |
| `check-source` | `--source [--source-encoding --build-map --title-only --exclude-chapters --reason]` | Check the active range and heading order. Inspect the staged chapter map and commit the approved rows with W1. |
| `slice-window` | `--novel N --batch B --mode MODE --chapters EXPR --out-dir DIR [--radar FILE]` | `w2-source` and `w4-semantic` carry applicable cues and exceptions. `w4-native` supplies only target prose. |
| `reduce-staging` | `--novel N --batch B --stage STAGE --inputs FILES [--out FILE] [--check-only] [--emit-2b-packs]` | Combine submitted items and surface conflicts. JSON Lines (.jsonl). W2 `research_groups` (1-based). |
| `migrate-novel` | `--novel ID (--dry-run \| --apply) [--patch-file FILE]` | Only an authorized v1 novel. Preview first. Apply with a verified backup. REVIEW means independent comparison remains due. |
| `switch-w3-lane` | `--lane agent_direct` or `--lane external_adapter --adapter NAME` | Keep previous work. Check which chapters are still due and prepare the right delivery. |
| `w3-next` | `--chunk-id --chapters [--lines FIRST LAST] [--check-only] [--sample-guidance FILE] [--direct] [--reissue] [--same-worker-prev ID]` | Read the shared brief and the scene. Use the accepted sample and corrections for later chapters. Only use `--direct` when asked to skip the sample. A reissue creates a fresh output path. Once the earlier worker has stopped, an unfilled assignment can be narrowed and its remainder assigned under a new ID. Preserve the scope if a translation already exists. Use only for contiguous work by the same worker in one session. After interruption use `--reissue` without it. |
| `w3-record` | `--chunk-id --output [--newterms TSV]` | Record the translation at the assigned path after checking it against the source. TSV rows contain source, target and category. |
| `begin-w4` | `[--chapters] [--reopen]` | Work on staging/W4.txt from CURRENT or the first RAW0. Compare any intervening edits before reopening. The earlier draft is retained separately. |
| `build-review-pkg` | `[--full-scenes] [--keep JSON] [--chapters EXPR] --out-dir` | Supply consequential KEEP items with chapter_id and line (include exact text on reuse). Give QA read_parts and both texts. Open independent.json for gaps or discrepancies. Recheck affected scenes after feedback. |
| `accept-w4` | `--accept SHA256` | Only after the reader accepts the full reviewed result. Use the digest of that exact draft. A changed draft or base requires another look. |
| `close` | `[--completed preparation/draft/reader]` | Main reviews W6 before closing the completed scope. Export or publication is a separate request. |

## 2. `integrity`

| Subcommand | Key flags | Behavior |
|---|---|---|
| `sha256` | `--file [--expect]` | Computes/verifies file SHA-256 (exit `6` on mismatch). |
| `core-hydration-zip` | `--action <build\|extract\|check-live-manifest> [--zip <path>] [--target-dir <dir>] [--live-system-versions <path>]` | Build only from verified tracked files and their manifest. Use a new workspace ZIP path or refresh the default cache. Extract into a clean empty directory using an independently trusted manifest. Supply `core/WORKSPACE.json` separately. Recheck runtime bytes before writing. For stale, incomplete or interrupted copies, start again in a fresh folder. |
| `project-w2-delivery` | `--novel --batch --out-dir [--adapter --adapter-config --style-file] [--w2-decisions FILE]` | Use a new folder under deliveries. Choose the adapter for the selected app, or agent_direct for Master v1. Custom defaults to novels/<id>/custom_adapter.json unless --adapter-config is supplied. Only v1 Direct accepts --w2-decisions here. |
| `verify-w2-delivery` | `--novel N --batch B [--out-dir D] [--adapter ID] [--w2-decisions FILE] [--zip ZIP \| --out-zip NEW]` | Omit directory and decisions for Direct v2. App and v1 packages require a directory. Only v1 takes --w2-decisions. Compare real files. A valid ZIP does not prove app import. |
| `validate-w3-chunk` | `--novel --batch --chunk-id (--output or --candidate-file PATH/-) [--newterms]` | Check the assigned translation without recording it. For final output run only `w3-record`, which validates and records. |
| `merge-w3-direct` | `--novel --batch` | Join verified translations in source order. Inspect seams, conflicts and new terms before intake. |
| `intake-raw0` | `--novel --batch --raw0 [--delivery-id] [--origin]` | Supply the verified delivery ID for app output. Direct checks the exact merged file. Check order, body, language and delivery. Preserve RAW0 and leave CURRENT untouched. |
| `upgrade-zip` / `upgrade-recover` | `--latest or --zip [--base-dir --check-only --allow-retire]` / `--patch-id` | Follow UPGRADE.md. Inspect the pending journal before recovery. |

## 3. `patch`

`term` · --novel ID (--add | --update) --source TEXT --target TEXT. --canonical-id selects a homonym. --stdin accepts a UTF-8 object or array. --patch-file accepts JSON or JSONL. Use --alias for an alternate spelling and --category for classification.

One entry, several renderings. Hoshikawa → Captain Hoshikawa

python -B untw.py patch term --novel demo --update --source 星川 --target "Captain Hoshikawa" --from-chapter 101

Narrow with --through-chapter, --edition-id, --sense-id or --condition. “From now on” concerns future work. When a flat delivery crosses a boundary, preserve both readings in the brief and review in context.

`--sense-id` sets a scoped target in `uses[]`. To edit a meaning, read the entry by ID and send the full edited `senses` list via `patch term --patch-file` or `--stdin` without scope. Example for a single-sense entry.
`{"op":"update","canonical_id":"T1","senses":[{"sense_id":"S1","meaning":"A Ninh","usage_type":"proper_noun"}]}`

`apply-reader` · --novel ID --chapter N --before TEXT --after TEXT. Add --previous or --next for repeated lines. Use --batch ID --draft for W4. --stdin or --patch-file accepts {"chapter_id":1,"before":"…","after":"…"} or an array of original-coordinate edits. Use line (physical, from 1) for repeated text, LF for multiple lines and delete_line for full line deletion. A detached --reader needs a new --out.

`bulk-replace` · --novel ID --chapters RANGE --find TEXT --replace TEXT. Use --check-only for a broad preview, then examine ambiguous matches before writing. --rules-file matches the original line from left to right. A whole phrase takes priority over its components. Resolve partial overlaps or conflicting edits to the same text before writing. No chaining. Preview a separate pass for deliberate follow-up edits. Reader edits preserve other chapters and exports.

## 4. `export`

Use `w5-export` with `--novel --out-dir` and a single `--batch`, cross-batch `--chapters 2,5-7`, or a standalone `--reader-file`. Use a fresh output path. Choose `--reader-only` or `--publish-only` for just one output. Check the actual chapters, notes, formatting and any optional `--out-zip` before handing over the files. `--note-mode` supports keep, endnotes and strip. For a custom publish format provide `--custom-template`. Local output is separate from posting.

## 5. `radar` (`core/workflow/helpers/radar.py`)

| Subcommand | Key Flags | Behavior |
|---|---|---|
| `scan` | `--novel --batch --out [--draft]` | Dynamic Unicode `density_factor`, `>20x` runaway, `arinashi`, NFC punctuation/brackets/ellipsis/empty-parens/em-dash, `mid_sentence_prefix_regex`, count-aware CJK `亿/億` magnitude + `colloquial_shorthand=True` for prose CJK numerals (`三百五 -> 350`), `longest_match`, `mixed_script`, `reverse_glossary_leak`, `double_bracket`, `duplicate_paragraph >= 60`, optional zh OCR noise, policy-driven multilingual `explicit_profanity` advisory, `deprecated_targets[]` + `SOURCE_EXPLICIT_EXCEPTION`, `MANUAL_ALIGN_REQUIRED`. JSON Lines (.jsonl). |
| `sweep-family` | `--novel <id> --batch <id> (--pattern TEXT or --pattern-file JSON) [--out NEW] [--direction <target or target_to_source_reverse>]` | Find related passages in the selected batch. Inspect each in context. Existing results are preserved. |

Stdout uses text/parallel. JSONL carries matched_text and source_context or target_context by direction. Filter fields before printing. Start W4 with `radar scan --draft`.

## 6. `lint` (`tools/lint_harness.py`)

| Invocation | Key Flags | Behavior |
|---|---|---|
| `python -B untw.py lint` / `python -B tools/lint_harness.py` | `--strict`, `--core-only`, `--root <dir>`, `--scan-archive <whl_or_zip>`, `--json` | Runs deterministic harness sensors `S01..S05` (instruction cap, 0-symlink/case-collision, 5-ADE bridge sync, no global skill shadowing, SPDX & nested-license guard, Python 3.11 AST check, zero-stub & zero-leak filename/content/archive scan). Exits `0` on PASS, `1` on FAIL. |

## 7. `bridges` (`tools/sync_agent_bridges.py`)

| Invocation | Key Flags | Behavior |
|---|---|---|
| `python -B untw.py bridges` / `python -B tools/sync_agent_bridges.py` | `--check`, `--apply` *(mutually exclusive, required)*, `--root <dir>`, `--skip-root-bridges` | Checks (`--check`, exit `0` PASS / `1` FAIL) or regenerates (`--apply`) deterministic subagent wrappers for all 5 ADE targets (`.claude/agents`, `.codex/agents/*.toml`, `.opencode/agents`, `.cursor/agents`, `.github/agents`), validates `.codex/agents/*.toml` lossless syntax via stdlib `tomllib`, preserves user-authored agent files, and enforces `<= 20` lines on thin root bridges (`CLAUDE.md`, `.cursor/rules/untw-core.mdc`, `.github/copilot-instructions.md`). |
| `python -B untw.py upgrade` | `[--workspace OLD] (--latest or --zip ZIP) [--base-dir CLEAN] [--check-only] [--allow-retire] [--json]` | Follow UPGRADE.md for the installed launcher. Use a pinned ZIP from 1.5.13. A v2 caller can retire verified unchanged files with --latest. Preserve local conflicts. |
| `python -B untw.py crawl` / `publish` | `crawl doctor\|[--source hako] ...`; `publish [--target hako] doctor\|sync\|export-bundle\|plan-delete ...` | Optional pluggable crawler & publisher adapters (stdlib Core, lazy optional `.[hako]` Playwright, zero-orphan note diff, Smart Delete Router, Cloud -> PC `publish_bundle.json`). |

### Hako HTTP

Use the same commands for natural-language requests. Start with read-only inspection. Keep W5 and W6 independent of publishing.

- `inspect --site https://docln.sbs --category convert --series SERIES --book BOOK --id ID --json` reads the signed-in owner's order and editor hashes. Repeat `--id` for a bounded selection. Categories are `convert`, `translation` and `original`. Shared listings are read-only. Use the existing OS-local profile. Stop on login, access denial or rate limiting.
- `publish inspect --novel <id> --json` reads the ledger without changing it. Supply missing flags, especially `--category` for older ledgers or `--book` for multiple volumes. Only successful sync/manage operations remember the category.
- Use crawl for accessible public HTML. Stop on protected content. For an authorized series, inspect --id ID --with-content returns editors[].before for small selections. Keep private text local. Stay on the same site for writes. Requests honor delay_min_sec, delay_max_sec and remaining capacity. On 429 respect Retry-After and reconcile uncertain writes before continuing. Do not parallelize retries. If reconciliation returns remaining_ids, only the pending item was reconciled. Keep the packet and review outstanding IDs before resuming within consent. Do not resubmit closed items.
- In sync or manage edit, a repeated phrase can use {"old":"Rain","new":"Snow","right":"[note7]"} in edits. Copy immediate left or right context from the editor. Only old changes. If still ambiguous extend the context. Preserve the original HTML.
- `verify-bundle --folder DIR --sha256 DIGEST` checks an independently trusted digest, manifest and all chapters. `BYTES_VERIFIED` covers file integrity only. Before using a Reader bundle, compare its chapters and notes with the current Reader and the requested scope and note mode. A preview, bundle or its digest never authorizes a remote change. Keep independent editorial requests separate.
- `sync --novel N --batch B` previews Reader changes. UNMAPPED requires verified adoption. A TOC title, a missing chapter and a seed never grant create or retry rights. Native TXT batch is create-only.
- Use a private update.json in novels/N/staging/RUN. Preview with `sync --novel N --batch B --site SITE --packet RUN`. Add `--apply` only with authority for those exact changes.
- To undo the last AI edit on the site, preview `publish undo --novel N --packet RUN --site SITE --id ID` with a fresh run. Compare the remote changes and notes. Review any partial selection separately before applying. Never upload a local Reader to reverse a remote edit.
- On timeout, rate limiting or uncertain submission, respect Retry-After and use the same `sync --packet` command with `--reconcile` instead of `--apply`. It reads back without posting. BEFORE_OBSERVED alone cannot establish failure. After the owner independently confirms no change, add `--confirm-unapplied SHA256` using packet_sha256 from that reconciliation. Leave ambiguous results pending. Never resend the batch automatically.
- The packet contains novel, batch, site, series and book IDs as strings, category, owner self, purpose update, timezone-aware expires, order_sha256 from inspection and ordered items. Each item has integer chapter_num, before and after (chapter_id, title, complete, content as exact editor strings), reason, allow_title and edits as unique literal [old, new] text pairs. Preserve markup and completion. An unknown submit blocks the next write. Inspect by ID and compare the saved before and intended hashes before resolving it. Never replay on a title match.
- `plan-delete --novel N --chapters 101-102 --reason N/a` previews both mapped IDs in one selection. Read `native.serial_forms` for the individual operations and `native.expected_topic_comments` for the estimate. Older chapters normally generate one request each. A consolidated draft is for review only. A volume targets its entire membership. Removing a comment does not verify cancellation by moderators.
### Native administration on PC

Run `publish manage --novel N --packet RUN --site SITE --json` through the product launcher. Given a natural-language instruction, the assistant prepares one private `novels/<novel_id>/staging/RUN/request.json`, previews the actual selection, then uses the same command with `--apply` only after approval. Users need not write JSON. Reuse a selection for several chapters, never use a volume as a range shortcut.

Example request for a move after confirming the IDs in the owner's listing

```json
{"run":"move_one","novel":"demo","site":"https://docln.sbs","series":"12","category":"convert","book":"34","op":"move","id":"56","destination":"78","expires":"2030-01-01T10:00:00+07:00"}
```

Use the real expiry for the current operation. Each request needs run, novel, site, series, category, op, expires and the current book ID except where indicated. All IDs are decimal strings. Previews read official forms and save a private `prepared.json` with the approved baseline, editor backup where applicable and exact fields. Use a fresh run name if changing the plan. Check the packet again if the selection changes. No cookies or tokens belong in these files. The publisher only sends business fields to Hako.

| op | Additional input and behavior |
|---|---|
| create-book / rename-book | title. Omit book for creation. Rename preserves an empty download field and stops on an existing download. |
| order-books / order-chapters | order is the full permutation of book or chapter IDs. Omit book for order-books. |
| create | title, content as editor HTML, complete as "0" or "1" (default "1"). |
| batch | rows of title and plain text in the text field. 1–20 chapters, at most 5,000,000 UTF-8 bytes. No note anchors or HTML. Creation only. |
| move | id of the chapter and destination book ID. Move appends. Use order-chapters for a specific position. |
| edit | id, reason, before_sha256 from inspect and the requested changes. For prose use `edits` with unique literal `[old, new]` pairs. Keep tags, entities and note anchors intact. To attach or detach a note separately, use the current editor HTML in `content`. Remove its anchor before deleting a note. Supply `title` or `complete` only if requested. |
| note-create / note-edit / note-delete | id of the chapter. Set content for creation and editing. For editing or deletion, supply note_id. Use the returned new ID to attach the note with edit. |
| delete | ids is a nonempty list in the current book. Optional reason defaults to N/a. One form per chapter. PENDING_REQUEST refers to a new matching comment in topic 1610. Do not auto-post or remove comments. |
| delete-book | Exact title, empty membership verified independently, optional reason. Never use for selected chapters. |

Keep the run folder and private ledger together. A completed run returns its receipts without resubmitting. If the outcome is unknown, run the same command with `--reconcile` instead of `--apply`. It reads the server and closes the outstanding entry only on an exact match. If creation evidence is missing, keep it unresolved for manual review. Only if the owner confirms that nothing was submitted, use `--reconcile --confirm-unapplied SHA256` with the original packet digest. This checks that the whole plan and baseline are unchanged, closes the run locally and forbids replay. Never infer creation from a title.

## Finding the actual passages

Add `--batch C1_10 --query Hoshi` to `batch glossary-query` to locate source names, aliases and translations. Use `--draft` to inspect the W4 draft. Check the surrounding dialogue before deciding which occurrences correspond.

Use `radar sweep-family --novel demo --batch C1_10 --pattern Hoshi --pattern Star` to compare literal spellings on screen. Use `--side source` for the original or `--regex` for expressions. The result distinguishes occurrences from lines. Continue with `--limit 10 --offset 10` or save all matches to a fresh file with `--out`.

## Examples

- `python -B untw.py batch init-novel --novel demo --source-lang ja --target-lang en`
- `python -B untw.py batch check-source --novel demo --batch C1_2 --source novels/demo/SOURCE/ORIGINAL/book.txt --build-map`
- `python -B untw.py patch term --novel demo --add --source 星川 --target Hoshikawa --category character.name`
- `python -B untw.py batch w3-next --novel demo --batch C1_2 --chunk-id a --chapters 1`
- `python -B untw.py batch build-review-pkg --novel demo --batch C1_2 --out-dir novels/demo/batches/C1_2/staging/review1`
- `python -B untw.py patch apply-reader --novel demo --chapter 1 --before "He nodded." --after "He shook his head."`
- `python -B untw.py batch glossary-query --novel demo --chapters 1 --query 星川`
- `python -B untw.py batch start --novel demo --range 1-2`
- `python -B untw.py batch resume --novel demo --batch C1_2` — With `--json`, RAW0 and a fully validated chunk list give counts. Add `--verbose` to restore the full `chunks` array.
- `python -B untw.py batch begin-w4 --novel demo --batch C1_2`
- `python -B untw.py export w5-export --novel demo --chapters 1-2 --reader-only --out-dir novels/demo/exports/book`

Look up a historical passage recorded in the chapter map. It never replaces the current Reader.

`python -B untw.py batch glossary-query --novel demo --history --chapters 1-3 --query Rin`

Main translates flat new_term → add and adjust_master → update after source review. Recheck 0-hit against variants and edition. Leave uncertain IP names for research, never approved. Use an open category and evidence-based gender or unknown. 
`patch term --patch-file` (JSONL)
```jsonl
{"op":"add","source":"雨木","target":"Amaki","category":"entity.character","gender":"unknown"}
{"op":"update","canonical_id":"T1","source_variants":["雨木君"]}
```

W4 · batch slice-window --mode w4-native · independent --full-scenes for complete text.
W5 · export w5-export requires --out-dir under exports/.
Hako · publish manage · request.json — combine one operation below with site, novel, series, book, category, run and expires (timezone included). Preview before approval. Keep the approved host. On HAKO_BUSY resume after the other operation finishes.
```jsonl
{"op":"create","chapter_num":1,"title":"C1","content":"<p>Rain.</p>"}
{"op":"batch","rows":[{"chapter_num":2,"title":"C2","text":"Wind."}]}
{"op":"edit","id":"71","before_sha256":"<editor digest>","reason":"Typo","content":"<p>Rain.</p>"}
{"op":"edit","id":"71","before_sha256":"<editor digest>","reason":"Typo","edits":[["old","new"]]}
{"op":"delete","ids":["71","72"],"expected_order":["71","72","73"],"expected_titles":{"71":"C1","72":"C2"},"reason":"Duplicates"}
```

- patch term --update --clear-source-variants clears all aliases on one term. Never combine with alias, scope, file or stdin.
- An adjacent duplicate stops the edit. Inspect --check-only and SOURCE. For intentional repetition use "confirm_adjacent_duplicate": true only on that single apply-reader edit.
- validate-w3-chunk accepts a candidate inside this batch’s staging directory or stdin (-). w3-record requires the assigned output.
- exports_dir with --batch is batches/<id>/exports/<fresh-name>/ under the novel. Across batches use novels/<id>/exports/<fresh-name>/. Keep the same relative paths on Drive.

### Direct · W2 → W3

After approval and checked writes on Master v2, use `python -B untw.py integrity verify-w2-delivery --novel N --batch B` for Direct. Verify source, edition, unresolved research and conditions before W3. No external package is needed. `batch w3-next` builds `brief_<sha16>.md` from canon and the approved sample. The input carries scoped terms and relationships. Check B/C, exceptions and CAST in the actual issued files.

Only v1 accepts `--w2-decisions FILE` with the approved list. An explicit empty list clears it. Preserve previously issued packets and hashes. Direct v2 uses neither this flag nor a separate delivery brief.

### Hako

`publish inspect --series S --category C` lists volumes only. Specify `--book` for chapters. For one novel, host and existing volume, repeat `--packet A --packet B` in order for `publish manage` (create/batch or edits separately) or `publish sync` (updates). Preview the chain and use `--apply` only after exact approval. On interruption inspect the ledger, reconcile uncertain packets individually and preview the rest again. Never blindly retry. Batch rejects HTML including images, notes and lines starting with `***` after left trim. Use HTML create for structured new chapters, escape text with `quote=False` and read back anchors. Edit published chapters in place.

Use sync for mapped edits. For approved same-volume append packets, repeat --packet in one manage invocation. On interruption reconcile before retrying. Only use replace_source_variants: true with an explicit replacement list to remove old aliases.

Read assigned read_parts in sequence, otherwise use the pack. Always read the Direct brief. Resume lists must_read and any unrecorded_on_disk IDs. Check legacy_verify_ids and warning_count at W2. Review the current candidate_sha. Link only verified exported_files or zip_relpath. Local export returns publish_authorized false.

Run `upgrade --check-reminder --json` once at writable session start unless upgrading. `hydrate --json` verifies against a separate live manifest.

### Master v2 and directed address

Relation --check-only returns preview rows by ID (null before for additions). Above 32 KiB of formatted UTF-8 JSON it omits the entire preview with preview_count. On `preview_omitted`, compare complete CAST and payload rows by ID. Match before_sha and after_sha across preview and write. The calls hold separate locks.

`relation` · `python -B untw.py patch relation --novel ID --patch-file FILE --check-only`. For an authorized write repeat without `--check-only`. Supply a JSON object or array of complete records. Each unique `id` adds or replaces one directed record. Specify `from` and `to` with novel-local `ids` and/or `triggers`, inclusive `from_ch` and `through_ch` (null for ongoing). Optional `self`, `call`, `note`, `condition`, `pin` and `edition_id` carry supported details. A pin works only during the interval. Example

```json
{"id":"mentor_1","from":{"triggers":["Ari"]},"to":{"triggers":["Mika"]},"from_ch":1,"through_ch":null,"call":"Captain","condition":"On duty"}
```

`batch migrate-novel` takes a separate optional JSON object. Each `terms` row identifies an existing `canonical_id` and supplies only supported corrections (`voice`, `usage_note`, `uses` or `senses`). Respect locks. `relations` supplies the complete initial list. `canon_style` and `domain_errors` are complete UTF-8 text strings. `profile_notes` replaces only the profile’s `notes` string, so retain valid existing notes. Omit untouched fields. See UPGRADE.md for preview, consent and recovery. Check the verified backup and actual output after `REVIEW`. Do not treat a later NOOP as independent approval.

Master v2 stores `canonical_id`, `source`, `target`, `category` and `decision_status`. Missing scope defaults to global. Preserve attested gender, aliases, `locked:true`, voice, structured conditions and sense IDs. A B/C entry needs meaningful `usage_note`. Submit complete valid scoped additions via `patch term --patch-file`. Resolve edition and chapter before matching. Never combine homonyms or select a later name for an earlier scene.

`batch reduce-staging --stage w2 --novel N --batch B --inputs INPUT --out OUTPUT --emit-2b-packs` returns `research_packs`, groups of up to 65 objects with `root` and one-based `rows` pointing to the single JSONL `rows_file`. Read every cited scene, keeping conditions and editions separate. Address `resolve_first`. Without the flag, W2 uses `research_groups`. Use `--check-only` without writing.

Main assigns each `review_groups` entry by `chapters` and `read_parts` on the same `candidate_sha`. Check `items` and `reading_bytes` including KEEP. A new group starts before adding a chapter would exceed 250 items or 320,000 UTF-8 bytes. Give an `oversized_chapter` its own reader and keep the chapter intact across all parts. Reconcile every group against required coverage.
