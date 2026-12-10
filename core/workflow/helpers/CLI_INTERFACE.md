# UNTW CLI Interface & Exit-Code Contract (`v1.3.0`)

All helpers live under `core/workflow/helpers/` and execute via **Python 3.11–3.15 stdlib only** (`0` third-party runtime dependencies). Internal workspace/novel/receipt paths enforce fail-closed containment (`check_input_path`), rejecting traversal (`..`), symlinks, UNC escapes, NTFS ADS, and cross-novel writes while allowing explicitly authorized user-external inputs (`allow_external=True` for external source files, custom templates, adoption scan folders, and W5 export targets).

## Root Launcher (`untw.py`)
`python -B untw.py <group> [args...]` (or installed wheel entrypoint `UNTW_ROOT=/path/to/workspace untw <group> [args...]`)
- Groups: `batch`, `integrity`, `patch`, `export`, `radar`, `diagnose`, `lint`, `bridges`, `--version`, `--help`.
- `diagnose` (`python -B untw.py diagnose [--novel <id>] [--workspace <path>] [--json]`): 100% read-only health check (`0` writes/locks) verifying Python `3.11–3.15`, `core/WORKSPACE.json`, all 5 helper imports, `SYSTEM_VERSIONS.json`, pending Tier-3 swap journals, `ACTIVE_BATCHES.json` schema, and `intent_*.json` WAL intents.
- Validates `UNTW_ROOT` (or explicit `--workspace`/`--root`) and `core/WORKSPACE.json` schema fail-closed (`exit 2`, `SITE_PACKAGES_WORKSPACE_FORBIDDEN` / `INVALID_WORKSPACE`), pins the workspace root on `sys.path[0]`, sets `GIT_TERMINAL_PROMPT=0`, and warns softly on Windows when workspace path length exceeds `120` chars.
- **Wheel vs Workspace Contract:** Installing a locally built wheel exposes the `untw` CLI entrypoint and `core`/`tools` Python modules; `untw --help`, `untw --version`, and subcommand `--help` work anywhere, while operational commands require `UNTW_ROOT` or `--workspace` (`--root` for `lint`/`bridges`) pointing to a full workspace (`git clone` or extracted `source.zip`) and refuse to run inside Python `site-packages/`.

## Standard Exit Codes
- `0` — `OK / NOOP`
- `2` — `USAGE / SCHEMA_ERROR`
- `3` — `GATE_BLOCKED` (`EGRESS_CONSENT_REQUIRED`, `PUA_OBFUSCATION_DETECTED`, `RETENTION_DROP_EXCEEDED`, `BODY_MISSING_GATE`, `TITLE_ONLY_GATE`, `DUPLICATE_CHAPTER_HEADING`, `A51` unmet, `AMBIGUOUS_FIRST_USE`, `QUEUED_FOR_HUMAN_REVIEW`, `ROLLOVER_NOT_ROLLBACKABLE`, `HEADING_CORRUPTION_BLOCKED`)
- `4` — `LOCK_BUSY` (non-blocking `.novel.lock` or `.system.lock` contention or Tier-3 recovery pending)
- `5` — `CONFLICT_OR_GUARD_VIOLATION` (`EXISTING_NOVEL_DISPATCH`, `E_REVERTS_FIX`, `NEGATIVE_KEEP_VIOLATION`, `CEO_LOCK_VIOLATION`, `AMBIGUOUS_HUNK_LOCUS`, `HUNK_LOCUS_MISMATCH`, `CROSS_SESSION_PENDING_CONFLICT`, `MISSING_PRESET_SNAPSHOT_BASELINE`, `POSTED_*`, `STALE_ATTEMPT_REJECTED`, `NEWTERMS_CONFLICT`, `FROZEN_EXPORT_IMMUTABLE`, `UNSYNCED_MANUAL_EDIT`, `PATH_CONTAINMENT_VIOLATION`, `CROSS_NOVEL_PATH_FORBIDDEN`)
- `6` — `IO_OR_ENCODING_ERROR`

---

## 1. `batch` (`core/workflow/helpers/batch.py`) *(group flags: `[--workspace <dir>] [--json] <subcmd>`)*

| Subcommand | Key Flags | Behavior |
|---|---|---|
| `init-novel` | `--novel --title --source-lang --target-lang --primary-genre --secondary-mixin --source-encoding --w3-lane --w3-adapter --qa-mode --review-scope --publish-format --reader-format --source-input-format --custom-template-path --post-w4-mode --author-note-policy --ruby-policy --check-only --register-local` | Step 0 triage (`EXISTING_NOVEL_DISPATCH`), 1-time frozen `effective_config` seed into `NOVEL_PROFILE.json`, `staging/seeded_preset_snapshot/`, `MASTER_GLOSSARY.terms=[]`. |
| `init-preset-snapshot` | `--novel [--source-lang --target-lang --primary-genre --secondary-mixin]` | Seeds `staging/seeded_preset_snapshot/` baseline for legacy pre-`v1.1.0` novels before `preset-refresh`. |
| `preset-list` | `[--kind source_language\|target_language\|genre\|all]` | Lists available user overrides (`user_config/presets/`) and tracked `presets/` (`4` source, `16` target, `7` genre); fails closed (`exit 2`, `MISSING_PRESETS_DIR` / `EMPTY_PRESETS_DIR`) if tracked presets are missing or empty. |
| `preset-scaffold` | `--kind <source_language\|target_language\|genre> --slug <id> --scope user [--from <base_slug> --display-name <label>]` | Scaffolds custom user presets strictly into `user_config/presets/` (never mutates tracked `presets/`). |
| `scan-adoption-inputs` | `--paths <file_or_dir ...>` | Pruned traversal detecting existing source, translation, and arbitrary `.json`/`.xml`/`.csv`/`.tsv` glossary/continuity files (`XXE`-safe, emitting `mapping_targets` strictly into `MASTER_GLOSSARY.json`, `CANON_STYLE.md`, and `DOMAIN_ERRORS_AND_LORE.md`), explicitly distinguishing unpublished translated drafts (`translated_draft_candidate`) from published chapters (`posted_chapters_candidate`). |
| `prefs-get` / `prefs-set` | `--language --adaptive-level --guidance-level --session-habit --lang-prof --host-environment --external-ai-assist --external-ai-tools --onboarding-env-captured --mark-nudge-shown --update-reminder <on\|off> --update-reminder-days <N> --mark-update-checked` | Reads/updates `user_config/USER_PREFERENCES.json` under workspace lock without bumping `authority_version` (`--mark-update-checked` resets the offline update reminder cycle after `/upgrade`). |
| `check-update-reminder` | `[--today <YYYY-MM-DD>]` | Zero-network workspace-locked check returning `should_remind` (`true` at most once per `update_reminder_interval_days` when no batch is `in_progress`, immediately advancing `last_update_reminder_at` under lock). |
| `probe-source` | `--source [--novel --source-lang --source-encoding --known-sha]` | Fallback decode, PUA ratio check, BOM/EOL report, SHA-gated `NEW\|RESUME\|DELIVER_ONLY`, stratified sampling checkpoint. |
| `convert-source` | `--input --out [--format --source-lang --source-encoding --ruby-policy --preview-scope --preview-limit]` | Dirty EPUB/DOCX/MD/TXT -> UTF-8 LF TXT; OPF spine + fallback, `<hr>`->`***`, `tategaki` strip, Ruby policies, LitRPG `<table>`, PUA hard stop (exit `3`). |
| `clean-source` | `--novel --source [--source-encoding --out --dry-run --apply --allow-above-posted-only]` | 2-phase hygiene using `effective_config.hygiene_patterns`, 2-in-1 guard, `>3%` retention red stop, `<= max_posted_ch` guard. |
| `glossary-query` | `--novel [--query --text-file --category --scope <all\|global\|contextual> --limit --cursor --expected-authority-sha]` | Fail-closed paginated query (`total_matches`, `has_more`, `truncated`, `next_cursor` w/ `filter_fingerprint`, full `senses`/`witness`/`negative_guards`/`remark` without loading full JSON). |
| `estimate` | `--novel --source` | 0-token pre-flight char/token estimator for `full_mode`, `light_mode`, `flagged_only`, and `agent_direct`. |
| `diff-view` | `--novel --batch --chapters [--layout stacked\|html\|table --out]` | `/compare` 0-token diff (default `stacked` hides identical `RAW0`; `html` escapes all novel text via `html.escape()`, stamps target `lang`/`dir`). |
| `parse-range` | `--expr` | Canonicalizes range expression -> `C<start>_<end>`. |
| `start` | `--novel --range --session [--edition --bridge-receipt --w3-lane --w3-adapter --qa-mode --review-scope]` | Bridge Guard, inclusive range & dir lock in `ACTIVE_BATCHES.json`, WAL-atomic `BATCH_STATE.json` + `authority_snapshot_at_start.json`. |
| `switch-w3-lane` | `--novel --batch --lane <external_adapter|agent_direct> [--adapter <name>]` | Switches active batch W3 lane cleanly before `raw0_sha != None`. |
| `resume` | `--novel --batch --session [--from-session --ceo-force-session-takeover]` | Verifies/rotates session ownership, truncates partial crash line in `QA_LEDGER.jsonl`, preserves sticky `CONTAMINATED`, returns `RESUME_FIRST_REDISPATCH_LAST` reconciliation (`w3_chunks` validate-first/resumable handles + `qa_ledger_streams_by_mode`). |
| `close` | `--novel --batch --session [--slot-generation --force-abandon --early-close-reason --ceo-force-session-takeover]` | Requires `A51` (plus unresolved/early-close guard) unless `--force-abandon`, releases slot in `ACTIVE_BATCHES.json`. |
| `check-source` | `--novel --batch --source [--source-encoding --build-map --ceo-exclude-receipt --title-only-evidence-receipt]` | Lossless decode, `DUPLICATE_CHAPTER_HEADING` + multilingual VIP stub + `TITLE_ONLY`/`BODY_MISSING` gates, stages `chapter_map_delta.jsonl`, binds `SOURCE_CLEAN.txt`. |
| `pending-terms` | `--novel --batch --source-clean --out` | Extracts recurring unknown term candidates into batch staging (masks known `MASTER_GLOSSARY.json` terms longest-match first to eliminate ghost sub-fragments and filters Simplified/Traditional CJK stopwords). |
| `w3-plan` | `--novel --batch [--chunk-size --target-chars --max-chapter-chars --mode sequential\|wave]` | Creates density-aware Lane B chunk schedule in `BATCH_STATE.w3_chunks` + `W3_MANIFEST.json`. |
| `w3-next` | `--novel --batch [--chunk --mode <sequential\|wave\|continuous_work_order> --max-chunks <N> --work-order-id <id> --session-ref --reclaim --force-reclaim]` | Claims next chunk (or bounded contiguous Work Order with shared static prefix in `continuous_work_order`), attaches native `worker_session_ref` without bumping `attempt_id`, or reclaims stalled chunk incrementing `attempt_id` (fails closed `CHUNK_OUTPUT_EXISTS_VALIDATE_FIRST` / `CHUNK_HAS_RESUMABLE_SESSION` unless `--force-reclaim`). |
| `w3-record` | `--novel --batch --chunk --lane-generation <int> --attempt-id <int> --status <validated\|failed> [--output-sha --task-result]` | Records attempt-scoped Lane B chunk status under `.novel.lock`, rejecting stale attempts (`STALE_ATTEMPT_REJECTED`) and verifying `continuity_pin` freshness. |
| `slice-window` | `--novel --batch --mode <w2-source\|w3-direct\|w4-semantic\|w4-blind-reader> --out-dir [--chapters \| --chunk] [--shared-global] [--provisional <json>] [--wave-hints <json>]` | Builds deterministic sliced context packs (`w2-source`: compact `MASTER_GLOSSARY_slice.json`, optional `--shared-global` compact SHA-scoped `W2_SHARED_GLOBAL_TERMS_<sha12>.json`, optional source-filtered `--provisional` `PROVISIONAL_WAVE_TERMS_slice.json` validated fail-closed on scope + `authority_sha256`; `w3-direct`: 6-layer KV-cache `prev_scene_v2` bundle deduplicating `CANON_STYLE`/`target_guidance`/`cast_block`, optional `--shared-global` static prefix, relevant-filtered `provisional_newterms` keeping 100% SHA pins; `w4-semantic`: Poka-Yoke `raw0_identical_to_reader` dedup omitting `raw0_slice.txt` when identical to `Reader_CURRENT` + optional non-blind `--wave-hints` `WAVE_DIAGNOSIS_HINTS.json`; `w4-blind-reader`: strictly `reader_blind_slice.txt` ONLY, fail-closed `BLIND_CONTEXT_CONTAMINATED` if `--provisional`/`--wave-hints` supplied). |
| `reduce-staging` | `--novel --batch --stage <w2\|w4> --inputs <jsonl ...> --out <staging_json>` | Deterministic zero-token staging reducer strictly inside batch `staging/`: preserves 100% of `covered_scope`, `task_results`, `chapter_done`, `radar_keep`, competing proposals, distinct loci, and advisory-only `possible_family_alias_clusters` (`advisory_only_never_auto_merge: true`), emitting ready-to-feed `provisional_handoff` (`w2`) or non-blind `wave_hints_handoff` (`w4`). |
| `build-review-pkg` | `--novel --batch --items <path> --out-dir <dir> [--max-concurrent <1\|2>] [--wave-max-items <n>] [--wave-max-bytes <n>] [--authority-scope scene\|chapter] [--review-topology auto\|single\|serial\|disjoint\|redteam] [--expected-reviewers 1\|2]` | Builds blind-safe W4 QA review packages enforcing `<= 2` concurrent reviewers (`1` continuous default or `2_PRIMARY_PLUS_REDTEAM`), lossless `scene`-scoped compact authority (with `ceo_lock` chapter SOURCE safety net and auto-fallback to `chapter`), lossless `raw0` deduplication, and shared authority SHA pinning. |
| `diff-master` | `--novel --batch` | Selective `stale` invalidation across `(reviewed_authority_version, live_authority_version]`, resetting reviewed/reconciliation flags cleanly. |
| `mark-reviewed` | `--novel --batch --chapters --input-sha [--authority-version --spot-checked --audited]` | Records chapter verification (`--spot-checked` valid ONLY in `light_mode + flagged_only`). |
| `mark-hold` / `unhold` | `--novel --batch --chapters --ceo-hold-receipt \| --ceo-unhold-receipt` | Moves chapters to/from `hold` (`unhold` transitions back to stale review before release). |
| `render-gate-report` | `--novel --batch --input --out-md --out-manifest` | Generates 2-tier clean-front Markdown (`0` raw SHAs/bytes, `100%` ID & verbatim `before`/`after`/`reason`) + clickable link to machine JSON manifest. |
| `mark-posted` | `--novel --batch [--range \| --chapters] --reader [--ceo-override-posted --reason <str>] [--ceo-republish-receipt]` | WAL-atomic `CHAPTER_MAP.csv` + `BATCH_STATE.json` `POSTED` byte-span SHA lock supporting contiguous `--range` or discrete `--chapters` (e.g. `102,107,144`) and frictionless `--ceo-override-posted --reason "..."` alongside `--ceo-republish-receipt`. |

## 2. `integrity` (`core/workflow/helpers/integrity.py`)

| Subcommand | Key Flags | Behavior |
|---|---|---|
| `sha256` | `--file [--expect]` | Computes/verifies file SHA-256 (exit `6` on mismatch). |
| `bridge-guard` | `--novel [--edition --bridge-receipt]` | Blocks `UNRESOLVED` source authority without approved receipt (exit `3`). |
| `check-egress-consent` | `--novel --service --files ... [--stage-chunks-dir --write-binding --notebook-id]` | `P0-1` Data-Egress Gate verifying `staging/egress_consent.json` approval, scope, SHA-256, and containment. |
| `verify-w2-delivery` | `--novel --batch --out-dir --delivery-receipt --w2-decisions [--out-zip]` | Validates delivery via active adapter, pinned `BATCH_STATE` delivery lane, `lineage_proven`, `master_sha256`, `ceo_lock`, and `w4_watchlist`. |
| `validate-w3-chunk` | `--novel --batch --chunk [--attempt-id --lane-generation --check-only --verbose]` | Rejects stale attempts or lane generations (exit `5`), runs 8-script + cross-Latin target scorer + per-chapter `NEGATIVE_KEEP` CJK allowlist + `verified_title_only_chapters`; `--check-only` runs read-only without `.novel.lock` or state mutation (safe for workers). |
| `merge-w3-direct` | `--novel --batch` | Single-integrator deterministic merge + `newterms_*.tsv` conflict gate (exit `5`) + deterministic `recurring_or_conflicting_newterms` summary for early W4 triage. |
| `intake-raw0` | `--novel --batch --raw0 --delivery-id` | 2-Stage Language Verifier (8-script + `MASTER_GLOSSARY` + `[...]` exemption, Kanji-in-`ja`), pinned delivery parity, WAL bind. |
| `check-a51` | `--novel --batch` | Enforces fail-closed `RAW0.txt`/`SOURCE_CLEAN.txt`/pinned `delivery_receipt` SHA parity, order-independent `F02` per-session `INDEPENDENT` vs `REDTEAM_CHALLENGE` blocking, strict Q1 live-SHA `adjudication_receipt` anti-waiver, optional `expected_reviewers` evidence-bound distinct sessions, `Fix-Loop Cap = 2`, sticky `CONTAMINATED`, and `0 PENDING` W4 queues. |
| `system-stage` / `system-apply` / `system-recover` | `--proposal` / `--patch-id --qa-receipt [--human-review-receipt]` | `P0-3` Tier-3 quiescence across all novels + `harness_surfaces.json` + temp-staging dry-run under lock; `LOCKED` blocked, `.py`/`presets/**` require `--human-review-receipt`. |

## 3. `patch` (`core/workflow/helpers/guarded_patch.py`)

| Subcommand | Key Flags | Behavior |
|---|---|---|
| `apply-reader` | `--novel --batch --patch-file [--ceo-lock-receipt --ceo-override-posted --reason <str> --override-protected-provenance]` | WAL-atomic Reader patch enforcing `expected_before_sha`, `UNSYNCED_MANUAL_EDIT` drift guard, locus disambiguation (`AMBIGUOUS_HUNK_LOCUS`), `HEADING_CORRUPTION_BLOCKED`, 4-scope `NEGATIVE_KEEP`, prospective `ceo_lock` count check, `POSTED` (auto-backing up snapshot to `history/posted_readers/` and atomically updating `CHAPTER_MAP.csv` when `--ceo-override-posted --reason "..."`), and `E_reverts_fix`. |
| `sync-manual-edit` | `--novel --batch [--baseline]` | `/save-edits`: records manual edits under `user_manual_edit` (`E_reverts_fix`), blocks `POSTED`/heading changes, leaves `NEGATIVE_KEEP` untouched. |
| `commit-deltas` | `--novel --deltas [--batch --stage-context w1\|w2\|w4\|w6\|new-adoption\|preset-refresh --adoption-receipt --gate1-approved --no-promotion --ceo-override-posted]` | 7-file Tier-2 WAL commit enforcing W4 Gate-1 / post-close W6 / Project Adoption / Preset Refresh boundaries, `ceo_lock` downgrade block, `ALIAS_COLLISION`, unique `keep_id`, and Controlled Self-Pruning. |
| `rollback` | `--novel --delta-id [--batch --ceo-override-posted]` | Key-level inverse rollback respecting `POSTED`, `ROLLOVER_NOT_ROLLBACKABLE`, and `seeded_preset_snapshot/`. |
| `compact-history` | `--novel [--keep-recent --prune-closed-staging --prune-old-exports --apply]` | Strips old snapshots + WAL-atomic `> 100` rollover for 11-col `ISSUES_AND_LESSONS.csv` and Union-Find `WORKFLOW_FEEDBACK_QUEUE.jsonl`. |

## 4. `export` (`core/workflow/helpers/export.py`)

| Subcommand | Key Flags | Behavior |
|---|---|---|
| `w5-export` | `--novel --batch [--publish-range \| --chapters] [--publish-only] --out-dir [--out-zip --publish-format --reader-format --custom-template --maintenance-tier --ceo-override-posted --reason <str> --ceo-republish-receipt]` | Multi-format (`plain_txt`, `markdown`, validated RTL/LTR EPUB 3, declarative JSON `custom` supporting `split_mode: "every_n_chapters"` and strict `{chapter}`/`{title}` `string.Formatter`), supports discrete `--chapters` and `--publish-only`, excludes `chapters_hold` from `FULL_Reader` AFTER full `POSTED` byte-SHA verification (`excluded_hold_chapters`), honest `verification_level`. |
| `freeze-exports` | `--novel --batch [--reason]` | Freezes verified prior exports (`FROZEN_EXPORT_IMMUTABLE`). |
| `glossary-export` | `--novel [--up-to-chapter --edition --format md\|txt --omit-summaries --include-legacy-unnumbered --out]` | `/wiki`: public allowlist only, defaults cutoff to latest `POSTED` chapter for `--edition`, escapes Markdown `\|`/`\n`, fail-closed `AMBIGUOUS_FIRST_USE` (exit `3`), filters `first_use <= N`. |

## 5. `radar` (`core/workflow/helpers/radar.py`)

| Subcommand | Key Flags | Behavior |
|---|---|---|
| `scan` | `--novel --batch --out` | Dynamic Unicode `density_factor`, `>20x` runaway, `arinashi`, NFC punctuation/brackets/ellipsis/empty-parens/em-dash, `mid_sentence_prefix_regex`, count-aware CJK `亿/億` magnitude + `colloquial_shorthand=True` for prose CJK numerals (`三百五 -> 350`), `longest_match`, `mixed_script`, `reverse_glossary_leak`, `double_bracket`, `duplicate_paragraph >= 60`, optional zh OCR noise, `deprecated_targets[]` + `SOURCE_EXPLICIT_EXCEPTION`, `MANUAL_ALIGN_REQUIRED`. |
| `sweep-family` | `--novel --batch --pattern-file --out [--direction <target\|target_to_source_reverse>] [--posted-history]` | Multi-match zero-width-guarded Layer-3 family sweep emitting `abs_line`, `nonempty_idx`, `span`, and aligned source/target context (`--posted-history` appends read-only historical `POSTED` hits via `CHAPTER_MAP.csv`). |
| `sweep-posted` | `--novel (--term <str> \| --pattern-file <json>) [--edition <id>] [--chapters <expr>] [--out <file>]` | Read-only Scope-2 historical errata scanner across `POSTED` snapshots registered in `CHAPTER_MAP.csv`, reporting matched chapters & 2–3 sentences of context before expanding Scope-2 fixes. |

## 6. `lint` (`tools/lint_harness.py`)

| Invocation | Key Flags | Behavior |
|---|---|---|
| `python -B untw.py lint` / `python -B tools/lint_harness.py` | `--strict`, `--core-only`, `--root <dir>`, `--scan-archive <whl_or_zip>`, `--json` | Runs deterministic harness sensors `S01..S05` (instruction cap, 0-symlink/case-collision, 5-ADE bridge sync, no global skill shadowing, SPDX & nested-license guard, Python 3.11 AST check, zero-stub & zero-leak filename/content/archive scan). Exits `0` on PASS, `1` on FAIL. |

## 7. `bridges` (`tools/sync_agent_bridges.py`)

| Invocation | Key Flags | Behavior |
|---|---|---|
| `python -B untw.py bridges` / `python -B tools/sync_agent_bridges.py` | `--check`, `--apply` *(mutually exclusive, required)*, `--root <dir>`, `--skip-root-bridges` | Checks (`--check`, exit `0` PASS / `1` FAIL) or regenerates (`--apply`) deterministic subagent wrappers for all 5 ADE targets (`.claude/agents`, `.codex/agents/*.toml`, `.opencode/agents`, `.cursor/agents`, `.github/agents`), validates `.codex/agents/*.toml` lossless syntax via stdlib `tomllib`, preserves user-authored agent files, and enforces `<= 20` lines on thin root bridges (`CLAUDE.md`, `.cursor/rules/untw-core.mdc`, `.github/copilot-instructions.md`). |
