# UNTW CLI Interface & Exit-Code Contract

### Reader outputs

Use `batch reduce-staging --stage w2-qa --preview-out FILE` outside the QA directory with the same decisions and `--proposal` input. Supply `--batch B --proposal FILE` to `patch term`. For W4, `keep_notes` takes chapter_id, line and reason for a retained line. Use `heavy: true` for substantial edits. Redirect long key lists directly to UTF-8 files in staging without truncation.

For Vietnamese publishing, `export w5-export --publish-format hako-txt --split-chapters 20` splits the publish copy only. `publish pack --novel ID --chapters 1-20 [--batch B | --file TXT] [--book ID] [--books-file MAP] [--images FILE]` writes `publish/hako_job.json` locally. `publish map --novel ID --import-inventory FILE` records unique mappings and reports ambiguous or missing chapters without certifying text. `publish admin set-imgbb-key --stdin` reads the key without browser setup. Reader input uses the project author note policy. Supplied TXT stays intact. Browser publishing honors browser_channel and headless (default on except login). Mention images only for the requested chapters.

`batch probe-source --source FILE --novel ID` checks the profile before batch creation (summary by default; pass `--full` for complete lists and all boundary samples). `check-source` writes only with `--build-map`. `radar sweep-family` accepts `--regex --limit --offset` on both sides. W5 `--use-publish-index` applies confirmed local display labels. Fast Hako keeps one ledger at (`publish/hako_ledger.json`).

In PowerShell 5.1 prefer UTF-8 files and `--patch-file` where supported, or pipe a here-string to `python -X utf8 -B -`. Set `$OutputEncoding = [Text.UTF8Encoding]::new($false)` first in a non-UTF-8 child shell and check `$LASTEXITCODE` immediately after each native command.
Put the closing marker at column one. PowerShell 5.1 `>` writes UTF-16LE. Write JSON with Python `encoding="utf-8"`. Resume at `<truncated>` and group progress updates.
~~~powershell
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
@'
print("UTF-8")
'@ | python -X utf8 -B -
~~~

Use `read_parts` first. Emit/open full `window.json` or `independent.json` only with `--debug-json` for diagnostics. Open as many assigned `read_parts` together as the host can return intact. Read in order and resume at any cutoff.

All helpers live under `core/workflow/helpers/` and execute via **Python 3.11–3.15 stdlib only** (`0` third-party runtime dependencies). Internal workspace/novel/receipt paths enforce fail-closed containment (`check_input_path`), rejecting traversal (`..`), symlinks, UNC escapes, NTFS ADS, and cross-novel writes while allowing explicitly authorized user-external inputs (`allow_external=True` for external source files, custom templates, adoption scan folders, and W5 export targets).

## Root Launcher (`untw.py`)
`python -B untw.py <group> [args...]` (or installed wheel entrypoint `UNTW_ROOT=/path/to/workspace untw <group> [args...]`)
- Groups: `batch`, `integrity`, `patch`, `export`, `radar`, `publish`, `hydrate`, `upgrade`, `diagnose`, `lint`, `bridges`, `--version`, `--help`.
- `python -B untw.py diagnose --json` inspects the workspace without changing project data.
- Validates `UNTW_ROOT` (or explicit `--workspace`/`--root`) and `core/WORKSPACE.json` schema fail-closed (`exit 2`), pins the workspace root on `sys.path[0]`, sets `GIT_TERMINAL_PROMPT=0`, and warns softly on Windows when workspace path length exceeds `120` chars.
- **Wheel vs Workspace Contract:** Installing a locally built wheel exposes the `untw` CLI entrypoint and `core`/`tools` Python modules; `untw --help`, `untw --version`, and subcommand `--help` work anywhere, while operational commands require `UNTW_ROOT` or `--workspace` (`--root` for `lint`/`bridges`) pointing to a full workspace and refuse to run inside Python `site-packages/`.

## Preview / Dry-Run Flag Contract (Actual Parsers)
- `--dry-run`: **only** `batch clean-source` and `batch migrate-novel`.
- `--check-only`: `batch init-novel`, `batch split-source`, `batch reduce-staging`, `batch w3-next`, `patch term|relation|apply-reader|bulk-replace`, and `integrity upgrade-zip`.
- **Preview by default, write requires `--apply`:** `publish pull`, `publish map`, `publish push`, `publish edit`, mutating `publish admin` operations (no `--dry-run` flag on `publish`).
- **Read-only by default:** `batch probe-source`, `batch resume`, `batch glossary-query`, `batch term-locus-delta`, `integrity validate-w3-chunk`, `integrity sha256`, `diagnose`, `publish admin doctor`.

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
| `init-novel` | `--novel --title --source-lang --target-lang --primary-genre --secondary-mixin --source-encoding --publish-format --reader-format --source-input-format --custom-template-path --author-note-policy --ruby-policy --check-only --register-local [--primary-source-file <path>]` | Step 0 triage, 1-time frozen `effective_config` seed into `NOVEL_PROFILE.json` (`lifecycle_status`: optional `active\|completed\|archived`), `MASTER_GLOSSARY.terms=[]`. External app lane flags are retired. Pinning copies the original into `SOURCE/ORIGINAL/` and verifies SHA-256. |
| `preset-list` | `[--kind source_language\|target_language\|genre\|all]` | List distribution presets. Preserve earlier project decisions when selecting guidance. |
| `scan-adoption-inputs` | `--paths <file_or_dir ...>` | Pruned traversal detecting existing source, translation, and glossary/continuity files (`XXE`-safe), explicitly distinguishing unpublished drafts from published chapters. |
| `term-locus-delta` | `--novel --batch --old-pattern <p...> --candidate-pattern <p...> [--max-evidence <n>]` | Exact `(chapter, line, start_col, end_col)` equivalence & overlap comparison on `SOURCE_CLEAN.txt` (`safe_exact_equivalence`). |
| `probe-source` | `--source [--novel --source-lang --source-encoding --known-sha --chapters] [--full \| --summary]` | **Summary by default**; pass `--full` for complete lists (>100 entries) and all boundary samples (`--summary` is accepted as an explicit no-op flag). Fallback decode, PUA check, BOM/CRLF/`trailing_eol`/`zero_blank_lines`/`compact`/`preserve` report, `POSTED_CLEAN_GUARD`, SHA-gated `NEW\|RESUME\|DELIVER_ONLY`, volume/boundary hints (~5 lines before/after suspected volume breaks), and honest `volume_stats`. |
| `convert-source` | `--input --out [--format --source-lang --source-encoding --ruby-policy --preview-scope --preview-limit]` | Dirty EPUB/DOCX/MD/TXT -> UTF-8 LF TXT; OPF spine + fallback, `<hr>`->`***`, `tategaki` strip, Ruby policies (TXT/MD Aozora needs `--source-lang ja`), LitRPG `<table>`, PUA hard stop (exit `3`). |
| `split-source` | `--source [--novel --source-lang --source-encoding] (--range <expr> --out <file> \| --out-dir <dir> [--chapters-per-part 100] [--max-part-mb 8.0]) [--check-only]` | Offline deterministic source splitter reusing `ChapterSpan` (0 batches opened, 0 authority writes, keeps `SOURCE/ORIGINAL/` immutable). Checks `excluded_preamble_bytes`. |
| `clean-source` | `--source FILE [--source-encoding ENC] [--dry-run] [--apply --plan-sha SHA --out NEW_FILE]` | Standalone requires `--source-lang LANG` and allows `--heading-regex`. For a project use `--novel ID [--edition E] [--allow-above-posted-only]` instead. |
| `glossary-query` | `--novel [--batch B] [--chapters EXPR] [--edition E] [--draft] [--history] [--offset N] [--query --text-file --category --scope <all\|global\|contextual> --limit --cursor --expected-authority-sha]` | Page terms with `--cursor` (`next_cursor` pins SHA/filters), scenes with `--offset`. Shared `--limit`. `total_matches`, `has_more`, `truncated`, full `senses`/`witness`/`negative_guards`/`remark`. `--batch` needs `--query TEXT`. Use `--history --chapters RANGE --query TEXT` without `--batch` or `--draft`. |
| `estimate` / `parse-range` | `estimate --novel --source` · `parse-range --expr` | Estimate workload; canonicalize range expression -> `C<start>_<end>`. |
| `pending-terms` | `--novel --batch --source-clean --out` | Extracts recurring unknown term candidates into batch staging (longest-match masking + stopword filter). |
| `start` | `--novel --range [--edition]` | Open a batch for this edition (no `w3_lane`/`w3_adapter` written). |
| `resume` | `--novel ID [--batch BID] [--verbose]` | Read-only files, pending writes and chunks. JSON includes `guide_paths` and `user_prefs` (`address_style`, `language_proficiency`, legacy `lang_proficiency`). `--verbose` restores full `chunks`. |
| `recover` | `--novel --intent` | Recover only the named interrupted write after checking scope and authority. |
| `check-source` | `--source [--source-encoding --build-map --title-only --exclude-chapters --reason]` | Preserves EOL/blank-line policy, verifies active range and heading order. Clean source, matched range, no deletions and `W1+W2` requested together -> report and continue directly; W1-only stops there. |
| `slice-window` | `--novel N --batch B --mode <w2-source\|w4-semantic\|w4-native\|w4-verify> --chapters EXPR --out-dir DIR [--lines EXPR] [--draft-sha SHA] [--radar FILE] [--debug-json]` | Default emits `read_parts` (`out` points to the first reading part; optional `--debug-json` emits `window.json` and points `out` to it). `w4-semantic` includes applicable cues, exceptions, and filtered radar (global signals go to Main once). `w4-native` supplies target prose only. `w4-verify` **requires** one chapter (`--chapters N`), `--lines 101,120` (physical draft lines), and `--draft-sha <sha>` from the `w4-native` window (±2 lines structured, ±5 drifted). |
| `reduce-staging` | `--novel N --batch B --stage <w2\|w2-qa\|w4\|w4-qa> --inputs FILES [--proposal FILE]... [--out PATH] [--check-only] [--emit-2b-packs]` | W2 assigns qa_id, flags pack conflicts in resolve_first. Main decides watchlists. Check source at write. 2B keeps locks and senses (~40 roots/35 KB), web_root_count counts distinct roots with needs_research_rows. w2-qa joins decisions and CAST to originals (--proposal) as read_parts in a new directory. Other modes write JSONL. |
| `migrate-novel` | `--novel ID (--dry-run \| --apply) [--patch-file FILE] [--clean-config [--include-user-prefs]]` | Authorized v1 novel migration or retired-config cleanup. `--patch-file` accepts JSON keys `terms`, `relations`, `canon_style`, `domain_errors`, `profile_notes` — **the three text keys replace the entire file/field** (omit unchanged keys; compare full old vs. proposed text preserving exceptions since preview returns bytes/issues only; apply only the exact previewed file with 0 issues). Match each `terms[]` entry by `canonical_id`. Omit unchanged keys. Supply the full revised `uses` or `senses` list including retained exceptions. `[]` clears it. `--clean-config` runs independently of Master v2 status: diffs, backs up, and removes retired keys (`default_w3_lane`, `default_w3_adapter`, `w3_lane`, `w3_adapter`, `no_ask_lane`) at the targeted scope (`--include-user-prefs` also cleans `user_config/USER_PREFERENCES.json`). `REVIEW` means independent review remains due. |
| `w3-next` | `--chunk-id --chapters [--lines FIRST LAST] [--check-only] [--reissue] [--same-worker-prev ID]` | JSON `guide_paths` stay outside the brief. Emits `brief_<sha16>.md` and `<chunk>_<hex>/input.md` with context, terms and directed relations. Send the role card separately. When ready, pre-issue 2–3 contiguous chunks for sequential translation by the same worker in one session and brief. Omit `--same-worker-prev` on the first. Point `--same-worker-prev ID` only to the preceding assigned chunk. Use the real tail for a recorded chunk. After worker or context loss, use `--reissue` without `--same-worker-prev` for missing work and check the seam. Read all `read_parts` in order when a packet is issued. |
| `w3-record` | `--chunk-id [--output] [--newterms TSV]` | Validates the assigned translation via `validate-w3-chunk` and records it. TSV columns are source, target, category. |
| `begin-w4` | `[--chapters] [--reopen]` | Opens `staging/W4.txt` + `staging/W4.json` from `Reader_CURRENT.txt` or initial `RAW0.txt`. Returns `handoff_files` (incl. `staging/W3_HANDOFF.md`), `w3_newterms_summary`, and open questions. `--reopen` saves old draft under `staging/interrupted_<hex>/`. |
| `render-report` | `--json --novel N --batch B [--report-notes FILE --out-dir NEW_DIR]` | After QA list net keys or supply both flags under batch staging outside QA packets. JSON uses `basis_sha` + `candidate_sha`, `notes[]` (`chapter_id, before_line, after_line, group, reason`), `group_notes[]` (`before, after, group, reason`) for ≥2 identical mechanical edits under identical conditions. Do not overlap keys. Fill `missing_keys` and render anew. No checkpoint or acceptance. |
| `build-review-pkg` | `[--delta-from <sha>] [--full-scenes] [--keep JSON] [--chapters EXPR] [--debug-json] --out-dir` | JSON `guide_paths`, neutral diff and `KEEP` (`{chapter_id, line}`), `read_parts` + `w4_diff_report.md` (`independent.json` only with `--debug-json`). One owner per family (`first_chapter`; excluded owners return `unassigned_remaining_in_batch`). `--delta-from <sha>` omits `--chapters` and uses the last complete non-debug candidate SHA. |
| `accept-w4` | `--accept SHA256` | Accept exact reviewed and approved SHA into `Reader_CURRENT.txt`. Block clear editorial/OCR markers anywhere before WAL. Edits after QA checkpoint return fresh `diff_report`. |
| `close` | `[--completed preparation\|draft\|reader] [--keep-staging]` | Main reviews W6 before closing. After commit and readback, auto-cleans regenerable staging artifacts of the closed batch only (skipped on `--keep-staging`, errors, already-closed batches, or `preparation`/`draft`). Preserves `*HANDOFF*`, `sample_guidance*`, `W1_NOTES.md`, unique reports, undigested newterms, Drive metadata, and unrecognized files; never follows symlinks/junctions/hardlinks. Returns `staging_cleaned_files` and `staging_cleaned_bytes`. |

---

## 2. `integrity` (`core/workflow/helpers/integrity.py`)

| Subcommand | Key flags | Behavior |
|---|---|---|
| `sha256` | `--file [--expect]` | Computes/verifies file SHA-256 (exit `6` on mismatch). |
| `core-hydration-zip` | `--action <build\|extract\|check-live-manifest> [--zip <path>] [--target-dir <dir>] [--live-system-versions <path>]` | Build from verified tracked files and manifest; extract into an empty directory using an independently trusted manifest. Supply `core/WORKSPACE.json` separately. |
| `verify-w2-delivery` | `--novel N --batch B` | Clean delivery returns `OK`. Soft debt returns `OK_WITH_WARNINGS`, `warning_count` and `warnings` (still exit 0, W3). Inspect each patch warning too. Resolve or disclose debt. Verify again after edits before issuing chunks. Verifies Direct W2 readiness from Master v2 (no delivery folder): source, range, edition, Master, CAST, CANON, unresolved debt -> returns `w2_verified` plus `expired_scope_hits` (from raw Master/CAST for active edition/chapters before filtering). External delivery & `switch-w3-lane` are retired. |
| `validate-w3-chunk` | `--novel --batch --chunk-id [--output or --candidate-file PATH/-] [--newterms]` | Read-only. Check inputs, UTF-8, headings/body, spacing, nested quotes, dangling marks, mid-word symbols and joined turns. Block clear editorial/OCR markers, keep system tags. Use `--newterms` first, else read `newterms.tsv` beside the assigned output unless `--candidate-file` is set. |
| `merge-w3-direct` | `--novel --batch` | Join validated chunks in order into `staging/merged_<sha16>.txt`. Pin `w3_merged_sha`. See `check_summary` for counts, `check` for highlights and `notes_path` for `staging/w3_newterms_merged.json` if present. |
| `intake-raw0` | `--novel --batch [--raw0] [--origin <w3_direct\|manual>]` | Accepts the W3 merge matching `w3_merged_sha` and blocks editorial/OCR markers. Preserve origin. For `manual`, report marker counts and coordinates even on `NOOP` for repair in W4. Checks batch/edition/source, UTF-8, order, body, confirmed `TITLE_ONLY`, language, spacing; identical bytes return `NOOP` preserving origin. Binds immutable `RAW0.txt` leaving `Reader_CURRENT.txt` intact.  Auto-find Direct merge. Manual requires `--raw0`. |
| `upgrade-zip` / `upgrade-recover` | `--latest or --zip [--base-dir --check-only --allow-retire]` / `--patch-id` | Shared `_post_check` after lock release for `--latest`, `--zip`, and real `NOOP` (not preview/check-reminder). Cleans retired marker fields during valid upgrade. See [UPGRADE.md](../../../UPGRADE.md). |

---

## 3. `patch` (`core/workflow/helpers/guarded_patch.py`)
JSON ≤32 KiB. All patch commands take `--full-output` up front. Never repeat writes. Term notes >300 chars warn. Applies even without `--json`. `patch term --check-only` returns `before_diff` by ID. Distinguish `absent` from `value: null`.

- **`term`:** `--novel ID (--add | --update) --source TEXT --target TEXT` (`--check-only` previews). `--canonical-id` selects a homonym; `--stdin`/`--patch-file` accept JSON/JSONL (`op`: `add`/`update`; `[]` without `replace_source_variants` merges rather than clears; never auto-deletes `remark`). Checks active alias ownership after ordered updates in RAM (both merge orders, ID restoration, homonyms, `negative_guards`, debt, CAST), and lingering old targets across `usage_note`, `uses`, and all prior targets (distinguishing case-only changes) — fail-closed before write. Scoped `target` and `usage_note` may accompany global `remark` and merged aliases. Do not replace full `uses[]/senses[]` in that update. Pass reduced JSONL with its assigned IDs via `--proposal FILE` to verify `(pack, qa_id)`. Flags: `--alias`/`--source-variants`, `--category`, `--gender`, `--remark`, `--witness`, `--decision-status`, `--from-chapter`, `--through-chapter`, `--edition-id`, `--sense-id`, `--condition`, `--replace-source-variants`, `--clear-source-variants`.
  - To edit a meaning, send the full edited `senses` list without scope:
    `{"op":"update","canonical_id":"T1","senses":[{"sense_id":"S1","meaning":"A Ninh","usage_type":"proper_noun"}]}`
- **`relation`:** `python -B untw.py patch relation --novel ID --patch-file FILE [--check-only [--id ID]…]`. Returns `before_sha`/`after_sha` pair across preview and apply (separate locks). Flags lost/moved IDs per side; check `ID ↔ source ↔ role` even on new rows. Shows both endpoints (`ID · source → target (type)`), direction, interval, and before/after; filter with `--id`.
  ```json
  {"id":"mentor_1","from":{"triggers":["Ari"]},"to":{"triggers":["Mika"]},"from_ch":1,"through_ch":null,"call":"Captain","condition":"On duty"}
  ```
- **`apply-reader`:** `--novel ID --chapter N --before TEXT --after TEXT` (`--previous`/`--next` for repeated lines; `--batch ID --draft` in W4; `--stdin`/`--patch-file` for multi-line hunks, physical `line` from 1, `delete_line`, `confirm_adjacent_duplicate`). Preview and write share post-edit checks emitting located signals (deleted hunk phrase, seam duplicate, residual variant, suspect number/unit/negation flip, layout/bracket mismatch) + single-pass `batch_remaining_hits`/`remaining_in_batch` (>25 hits show total + 10 samples; use `--debug-json` or focused sweep for all). On live Reader writes (post-W4, non-`--draft`), blocks clear editorial/OCR markers in resulting changed chapters before commit and in `--check-only` (without scanning out-of-range debt or locking an active W4 draft; removing old markers succeeds).
- **`bulk-replace`:** `--novel ID --chapters RANGE (--find TEXT --replace TEXT | --rules-file FILE) [--draft] [--regex] [--ignore-case] [--allow-heading-edit]` (`--check-only` previews; `--rules-file` matches left-to-right, longest phrase wins, no chaining). Shares post-edit signals and post-W4 live-Reader editorial-marker guard with `apply-reader`.

---

## 4. `export` (`core/workflow/helpers/export.py`)

`w5-export` accepts `--novel --out-dir` and a single `--batch`, cross-batch `--chapters 2,5-7` or `--publish-range`, or standalone `--reader-file`. Supports `--reader-only`, `--publish-only`, `--publish-format <plain_txt|markdown|epub|custom|hako-txt>`, `--custom-template <file.json>` (custom layouts can set `split_mode="every_n_chapters"`, `split_chapters` and target header templates), `--split-chapters N` for Hako TXT, `--use-publish-index`, `--note-mode <keep|endnotes|strip>`, `--author-notes <keep|strip>`, `--out-zip` and EPUB `--cover FILE --author NAME`. Blocks clear editorial/OCR markers in exported text (incl. standalone files) and verifies readback after write. Local output never implies remote publication.

---

## 5. `radar` (`core/workflow/helpers/radar.py`)

| Subcommand | Key Flags | Behavior |
|---|---|---|
| `scan` | `--novel --batch --out [--draft]` | Full batch (range → `sweep-family`). Unicode `density_factor`, runaway/arinashi, NFC punctuation/brackets, magnitude/numeral checks, `longest_match`, `mixed_script`, `reverse_glossary_leak`, duplicate paragraphs, editorial/OCR markers, profanity advisory. Groups by chapter/entity/sense/signal/target status (all coordinates, one sample each). Exempts active B/C & `uses[].target` phrases in scene (never global ASCII token exemption). Keeps empty/zero-width pattern guard. |
| `sweep-family` | `--novel <id> --batch <id> (--pattern TEXT or --pattern-file JSON) [--out NEW] [--draft] [--chapters] [--side reader\|source] [--direction target\|target_to_source_reverse] [--regex] [--limit N] [--offset N]` | Search ignores case unless a JSON regex sets `"case_sensitive":true`. Source-only implies reverse. Context in scope, summary outside. No edits or overwrites. |

Stdout uses `text`/`parallel`; JSONL uses `matched_text` and `source_context`/`target_context`. Start W4 with `radar scan --draft`.

---

## 6. `lint` (`tools/lint_harness.py`) & `bridges` (`tools/sync_agent_bridges.py`)

| Invocation | Key Flags | Behavior |
|---|---|---|
| `python -B untw.py lint` | `--strict`, `--core-only`, `--root <dir>`, `--scan-archive <whl_or_zip>`, `--json` | Deterministic sensors `S01..S05` (entrypoint, 0-symlink/case-collision, bridge parity, no shadowing, SPDX/AST 3.11, zero-stub/zero-leak). Exits `0` PASS, `1` FAIL. |
| `python -B untw.py bridges` | `--check`, `--apply` *(mutually exclusive)*, `--root <dir>`, `--skip-root-bridges` | Checks or regenerates subagent wrappers for all 5 ADE targets (`.claude/agents`, `.codex/agents/*.toml`, `.opencode/agents`, `.cursor/agents`, `.github/agents`) and thin root bridges (`<= 20` lines). |

---

## 7. Fast Hako (`publish`)

### 7.1 Download your own story

On PC, use `publish admin login` for the user to sign in only if needed. Ask for a link only when the story is unknown.

`publish pull --novel N [--series URL] (--chapters EXPR | --book REF | --all) [--format txt|markdown|epub] [--cover FILE] [--author NAME] [--refresh|--rebuild] [--apply]`

`publish pull` downloads your own story only. Preview by default. `--apply` saves locally without POST or ledger writes. Repeat to resume, `--refresh` to refetch or `--rebuild` offline. Check missing chapters and notes before delivery.

On a new PC use an existing `novels/<ID>/` folder and supply the story link if no ledger exists. Pass the volume ID or link to `--book`. Preview `publish map` if you only know its position. Chapter images remain links. For EPUB via `pull` or `w5-export` use `--author NAME` and `--cover FILE` (PNG/JPEG in `novels/<ID>/assets/`).

### 7.2 Fast Hako (`core/workflow/publishers/hako.py`)
Vietnamese targets only. Ledger `novels/<ID>/publish/hako_ledger.json`. `--book` accepts an ID or book link. `create-book` returns `book_id`.

**URL UX:** If the ledger lacks a series ID, supply `--series`. If missing ask for the **Hako story page link**. `--series URL` accepts both story page links (`/truyen/...`, `/ai-dich/...`, `/sang-tac/...`) and `/action/series/{id}/manage` (extracts series ID directly and infers public section from same-ID chapter links on that page, no extra GET).

| Command | Standard syntax | Behavior |
|---|---|---|
| `publish map` | `python -B untw.py publish map --novel N [--series URL] [--site URL] [--release-missing EXPR \| [--category convert\|translation\|original] [--chapters EXPR] [--book ID]] [--apply]` | Preview by default; `--apply` writes verified mappings to `hako_ledger.json`. Matches by site/series/category/book/ID/publish index/NFC title/order; flags duplicates, resets, extras, and ID conflicts. Preserves host & public section URL. Only map and first book creation accept verified empty inventories. Never guess the section. |
| `publish push` | `python -B untw.py publish push --novel N [--series URL] --chapters EXPR [--book ID] [--books MAP \| --books-file FILE] [--file PATH \| --batch BID] [--edition E] [--images FILE] [--repost] [--apply]` | Supply a default `--book` or map every chapter. Preview by default; `--apply` posts. Accepts Reader/PUBLISH or Hako TXT (`*** ` headers). Batches 1–20 plain-text chapters (`<=5,000,000` bytes incl. headers/separators/LF) per volume. Closes batch before HTML, images, notes, or `***`-leading body lines, creates singly at `/action/chapter/store`, then resumes. Auto-resolves allowed images before building HTML. Never auto-creates missing volumes. |
| `publish edit` | `python -B untw.py publish edit --novel N [--series URL] (--id ID [--before TEXT --after TEXT [--replace-all \| --occurrence N] [--drop-paragraph --edge first\|last] [--if-present]] [--left TEXT] [--right TEXT] [--title STR] [--note-id ID (--attach TEXT \| --detach)] [--image SRC] [--replace-url URL] \| --id ID --images-file FILE \| --edits-file FILE) [--reason STR] [--apply]` | Preview by default; `--apply` writes. Read the editor before editing. Preserve untouched bytes. Skip POST if unchanged. `--replace-all` replaces all non-overlapping matches in 1 pass (incompatible with `--left`/`--right`). `--edits-file` accepts a JSON list of chapter edits (`[{"chapter":156,"edits":[{"before":"...","after":"...","replace_all":true,"if_present":true}]}]` or `"id"`): runs in 1 browser session with at most `1 GET + 1 POST` per chapter (prose/title only, no duplicate IDs). Locks `<img>` and note-anchor sequences by default; chapter-boundary images use `--left=""` or `--right=""`. Preview samples real spans across chained edits, with context, repeated words and hidden counts, without extra HTTP. Reject editorial markers in outgoing title, text or notes. |
| `publish admin` | `python -B untw.py publish admin <op> [--novel N] [--series URL] [--id ID \| --ids ID,ID,... \| --chapters EXPR] [--book ID] [--title STR] [--content TEXT] [--note-id ID] [--order LIST] [--destination ID] [--reason STR] [--apply] [--json]` | `op` choices: `doctor`, `login`, `delete`, `create-book`, `rename-book`, `delete-book`, `note-create`, `note-edit`, `note-delete`, `order-books`, `order-chapters`, `move`. Only `move` accepts `--ids` or `--chapters`. `doctor --json` checks Playwright, browser profile, host, pacing and ImgBB status locally. It never calls the network or prints keys (see §7.3). `delete` distinguishes pending moderator requests from confirmed removal. Rename preserves non-empty `download` field. Notes require `chapter_id` and returned `note_id` (detach anchor before deletion). |

- Split volumes with `--books 249=49794,250-252=49795` or `--books-file FILE` (UTF-8 JSON). Map only chapters in this push’s `--chapters` range. Never overlap ranges. To resend only 33–34 in one volume, use `--chapters 33-34 --book ID`. Hako prose separates nested curly quotes and renders star-only breaks as `* * *`.
- Default `pacing: adaptive` follows server limits. Retry GET 429 once only with valid `Retry-After` up to 120 seconds. For longer waits report the resume time.
- On `batch_queue` check immediately, then wait 2/3/5 seconds if incomplete before sending more. `map --apply` reconciles each complete group. Only for a confirmed lost job, preview `publish map --novel N --release-missing 21-40`. Add `--apply` to clear whole absent groups. No POST. Check again before reposting because jobs can arrive late.
- `publish admin move --novel N --destination BOOK --ids 101,102` accepts 1–500 distinct IDs. Alternatively use `--id` or `--chapters EXPR` with verified ledger mapping. Check every ID arrived.
- `publish edit --id ID --images-file FILE` accepts one chapter number with images in anchor order. Keep text edits separate. Read back the editor after POST. Rename via `--edits-file` with `[{"id":"123","title":"Corrected chapter title"}]`.

In the body, `push` attaches `[[note: …]]` (1–500 characters, no nesting). After interruption, `publish map --apply` reconciles chapter IDs. Resume `publish push --apply` with unchanged input for unfinished chapters to check and attach `pending_notes`. If `HAKO_PENDING` persists, preserve the ledger, report the ID and check the editor. Never repeat an uncertain POST.

`--occurrence N` counts anchored matches from 1. Remove an exact boundary paragraph with `--before TEXT --after "" --drop-paragraph --edge first|last`. Allow absence with `--if-present`.
- **Safety fixes:** Detects same-site login redirects (`HAKO_AUTH`) before checking HTTP 200; escapes new prose once (allowing `A & B`, `[Hệ thống]`); checks full note-anchor and `<img>` sequences on every edit branch; reposts only after verified delete + explicit repost request.

### 7.3 Illustrated Chapters & ImgBB (§5.4)
- **URL resolution order (`publish push` / `publish edit`):**
  1. Direct HTTPS URLs pasted, in HTML, or in a supplied file (including `LINK_ANH_IMGBB*.txt`, R2, other hosts) — no API key needed.
  2. `"image_urls"` in `novels/<ID>/publish/hako_ledger.json` keyed by SHA-256 of exact image bytes (`{ "<sha256>": { "url": "https://i.ibb.co/...", "file": "assets/...", "uploaded_at": "..." } }`).
  3. Selected local files in `novels/<ID>/assets/` uploaded separately via stdlib `urllib.request` + `base64` (`POST https://api.imgbb.com/1/upload`, `key` + `image` in **POST body only**, never in URL, CLI args, stdout/stderr, tracebacks, logs, ledger, or releases). Writes valid URL atomically right away under lock.
- **Key lookup:** `IMGBB_API_KEY` env var first, then `user_config/hako_config.json["imgbb_api_key"]`. Keeps `_FORBIDDEN_SECRET_KEYS` for Hako credentials. Check settings with `publish admin doctor --json`. Compare `browser_profile_id` across workspaces. Never open, print or give `user_config/hako_config.json` to workers. Use safe fields such as `base_url`, `pacing` and `imgbb_configured`.
- **On `IMGBB_KEY_MISSING`** (only when uploading local uncached images):
  > “1. Sign in to [ImgBB](https://imgbb.com). 2. Open the [API page](https://api.imgbb.com) and click **Get API key**. You can paste the key in this private chat so I can save it and continue posting, or upload the images yourself and send the direct links.”
  On request use `save_imgbb_key`, preserve other fields and verify via doctor. Confirm without echoing the key.
- **On `IMGBB_UPLOAD_FAILED`:** report missing chapter/image and offer manual link fallback; never treat network failure as missing key or post incomplete chapters. Internal endpoint `/action/chapter/batch-store` rejects `<img>` (not a CLI command); illustrated chapters use single `create` at `/action/chapter/store` with `<img src="...">` at verified after/before anchors.
- **W5 boundary:** `export.py`, `Reader_CURRENT.txt`, and `w5-export` do not embed illustrations in chapter text.

---

## Examples

- `python -B untw.py batch init-novel --novel demo --source-lang ja --target-lang en`
- `python -B untw.py batch probe-source --novel demo --source novels/demo/SOURCE/ORIGINAL/book.txt --full`
- `python -B untw.py batch clean-source --novel demo --source novels/demo/SOURCE/ORIGINAL/book.txt --dry-run`
- `python -B untw.py batch check-source --novel demo --batch C1_2 --source novels/demo/SOURCE/ORIGINAL/book.txt --build-map`
- `python -B untw.py patch term --novel demo --add --source 星川 --target Hoshikawa --category entity.character --check-only`
- `python -B untw.py integrity verify-w2-delivery --novel demo --batch C1_2`
- `python -B untw.py batch w3-next --novel demo --batch C1_2 --chunk-id a --chapters 1`
- `python -B untw.py integrity intake-raw0 --novel demo --batch C1_2 --raw0 <merged-path>`
- `python -B untw.py batch slice-window --novel demo --batch C1_2 --mode w4-verify --chapters 1 --lines 101,120 --draft-sha <sha> --out-dir novels/demo/batches/C1_2/staging/verify1` *(optional `--debug-json` for `window.json`)*
- `python -B untw.py batch build-review-pkg --novel demo --batch C1_2 --out-dir novels/demo/batches/C1_2/staging/review1`
- `python -B untw.py batch build-review-pkg --novel demo --batch C1_2 --delta-from <sha> --out-dir novels/demo/batches/C1_2/staging/delta1` *(omit `--chapters` when using `--delta-from`)*
- `python -B untw.py patch apply-reader --novel demo --chapter 1 --before "He nodded." --after "He shook his head." --check-only`
- `python -B untw.py export w5-export --novel demo --chapters 1-2 --reader-only --out-dir novels/demo/exports/book`
- `python -B untw.py publish map --novel demo --series https://docln.sbs/ai-dich/12345-demo` *(also accepts `/truyen/...`, `/sang-tac/...`, or `/action/series/12345/manage`)*
- `python -B untw.py publish push --novel demo --series https://docln.sbs/truyen/12345-demo --chapters 150-169 --book 6789 --file novels/demo/exports/hako/part1.txt --apply`
- `python -B untw.py publish edit --novel demo --series https://docln.sbs/truyen/12345-demo --id 71 --before "old" --after "new" --apply`
- `python -B untw.py publish admin doctor`
- `python -B untw.py publish admin delete --novel demo --series 12345 --id 71 --apply`

### Shared Master v2 Projection & W4 Delta

- **Single shared projection** (`core/workflow/helpers/terms.py`) for W2, Direct, and W4: selects by edition/interval, scene cues, previous tail, both endpoints, narrator, active pin, aliases, and `uses`. Removes automatic full-remark loading on `linked` and removes the `len(data)<=4096` dump-all rule. Strips pure audit logs in worker copies while keeping craft conditions intact.
- **Review grouping & flat rendering:** `review_groups` splits whole chapters (`<=250` items, `<=320,000` real UTF-8 reading bytes; `oversized_chapter` solo), assigning each remaining family to **one owner** (`first_chapter` of edit pair; excluded owners return `unassigned_remaining_in_batch`). Flat `review_text()` keeps ±2 nonblank target lines, deduplicating exact physical `(chapter, line)` already shown in `After`/`KEEP` (preserving pure-deletion neighbors, source, `[ESTIMATED SOURCE]`, CRLF, CAST, exceptions) and single-lining unambiguous terms without altering `--debug-json` or `--full-scenes`.
- **Delta:** After output + meta/draft recheck, a complete non-debug Full or Delta atomically advances `staging/W4.json`’s `review_mark` (not proof of reading). Recheck changed, reopened and reverted families across the draft. Shift equal KEEP lines via opcodes. Replace/delete → CHANGE. For missing or corrupt anchors or drift (`REVIEW_CONFLICT`), explain and rebuild Full.
- Run `upgrade --check-reminder --json` once at writable session start unless upgrading. `hydrate --json` verifies against a separate live manifest.
