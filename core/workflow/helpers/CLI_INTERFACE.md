# UNTW CLI Interface & Exit-Code Contract (`v1.0.0`)

All helpers live under `core/workflow/helpers/` and execute via **Python 3.11–3.15 stdlib only** (`0` third-party runtime dependencies).

## Root Launcher (`untw.py`)
`python -B untw.py <group> [args...]` (or installed wheel entrypoint `UNTW_ROOT=/path/to/workspace untw <group> [args...]`)
- Groups: `batch`, `integrity`, `patch`, `export`, `radar`, `lint`, `bridges`, `--version`, `--help`.
- Validates `UNTW_ROOT` and `core/WORKSPACE.json` schema fail-closed (`exit 2` when missing or invalid), pins repo root on `sys.path[0]`, sets `GIT_TERMINAL_PROMPT=0`, and warns softly on Windows when workspace path length exceeds `120` chars.
- **Wheel vs Workspace Contract:** Installing the wheel exposes the `untw` CLI entrypoint and `core`/`tools` Python modules; full translation workspaces (containing `presets/`, `.agents/`, `novels/`, and `user_config/`) are operated from a Git checkout or Release ZIP pointed to via `UNTW_ROOT` or `--workspace`.

## Standard Exit Codes
- `0` — `OK / NOOP`
- `2` — `USAGE / SCHEMA_ERROR`
- `3` — `GATE_BLOCKED` (`EGRESS_CONSENT_REQUIRED`, `PUA_OBFUSCATION_DETECTED`, `RETENTION_DROP_EXCEEDED`, `BODY_MISSING_GATE`, `A51` unmet, `AMBIGUOUS_FIRST_USE`, `QUEUED_FOR_HUMAN_REVIEW`, `ROLLOVER_NOT_ROLLBACKABLE`)
- `4` — `LOCK_BUSY` (non-blocking `.novel.lock` or `.system.lock` contention or Tier-3 recovery pending)
- `5` — `CONFLICT_OR_GUARD_VIOLATION` (`EXISTING_NOVEL_DISPATCH`, `E_REVERTS_FIX`, `NEGATIVE_KEEP_VIOLATION`, `CEO_LOCK_VIOLATION`, `POSTED_*`, `STALE_ATTEMPT_REJECTED`, `NEWTERMS_CONFLICT`, `FROZEN_EXPORT_IMMUTABLE`, `UNSYNCED_MANUAL_EDIT`, `PATH_CONTAINMENT_VIOLATION`)
- `6` — `IO_OR_ENCODING_ERROR`

---

## 1. `batch` (`core/workflow/helpers/batch.py`)

| Subcommand | Key Flags | Behavior |
|---|---|---|
| `init-novel` | `--novel --title --source-lang --target-lang --primary-genre --secondary-mixin --source-encoding --w3-lane --w3-adapter --qa-mode --review-scope --publish-format --reader-format --source-input-format --custom-template-path --post-w4-mode --ruby-policy --check-only --register-local` | Step 0 triage (`EXISTING_NOVEL_DISPATCH`), 1-time frozen `effective_config` seed into `NOVEL_PROFILE.json`, `MASTER_GLOSSARY.terms=[]`. |
| `prefs-get` / `prefs-set` | `--language --adaptive-level --guidance-level --session-habit --lang-prof --mark-nudge-shown` | Reads/updates `user_config/USER_PREFERENCES.json` without bumping `authority_version`. |
| `probe-source` | `--source [--novel --source-lang --source-encoding --known-sha]` | Fallback decode, PUA ratio check, BOM/EOL report, SHA-gated `NEW\|RESUME\|DELIVER_ONLY`, stratified sampling checkpoint. |
| `convert-source` | `--input --out [--format --source-lang --source-encoding --ruby-policy --preview-scope]` | Dirty EPUB/DOCX/MD/TXT -> UTF-8 LF TXT; OPF spine + fallback, `<hr>`->`***`, `tategaki` strip, Ruby policies, LitRPG `<table>`, PUA hard stop (exit `3`). |
| `clean-source` | `--novel --source [--source-encoding --out --dry-run --apply --allow-above-posted-only]` | 2-phase hygiene using `effective_config.hygiene_patterns`, 2-in-1 guard, `>3%` retention red stop, `<= max_posted_ch` guard. |
| `glossary-query` | `--novel [--query --text-file --category --limit]` | Fast substring/variant query supporting unspaced CJK/JA/Thai without loading full JSON into chat. |
| `estimate` | `--novel --source` | 0-token pre-flight char/token estimator for `full_mode`, `light_mode`, `flagged_only`, and `agent_direct`. |
| `diff-view` | `--novel --batch --chapters [--layout stacked\|html\|table --out]` | `/compare` 0-token diff (default `stacked` hides identical `RAW0`; `html` escapes all novel text via `html.escape()`). |
| `parse-range` | `--expr` | Canonicalizes range expression -> `C<start>_<end>`. |
| `start` | `--novel --range --session [--edition --bridge-receipt --w3-lane --w3-adapter --qa-mode --review-scope]` | Bridge Guard, inclusive range & dir lock in `ACTIVE_BATCHES.json`, WAL-atomic `BATCH_STATE.json` + `authority_snapshot_at_start.json`. |
| `resume` | `--novel --batch --session [--from-session --ceo-force-session-takeover]` | Verifies/rotates session ownership, truncates partial crash line in `QA_LEDGER.jsonl`, preserves sticky `CONTAMINATED`, and returns deterministic `RESUME_FIRST_REDISPATCH_LAST` reconciliation (`w3_chunks` validate-first/resumable handles + `qa_ledger_streams_by_mode`). |
| `close` | `--novel --batch --session [--slot-generation --force-abandon --ceo-force-session-takeover]` | Requires `A51` unless `--force-abandon`, releases slot in `ACTIVE_BATCHES.json`. |
| `check-source` | `--novel --batch --source [--source-encoding --build-map --ceo-exclude-receipt]` | Lossless decode, `TITLE_ONLY`/`BODY_MISSING` gate, stages `chapter_map_delta.jsonl`, binds `SOURCE_CLEAN.txt`. |
| `pending-terms` | `--novel --batch --source-clean --out` | Extracts recurring unknown term candidates into batch staging. |
| `w3-plan` | `--novel --batch [--chunk-size --mode sequential\|wave]` | Creates Lane B chunk schedule in `BATCH_STATE.w3_chunks` + `W3_MANIFEST.json`. |
| `w3-next` | `--novel --batch [--chunk --session-ref --reclaim --force-reclaim]` | Claims next chunk, attaches native `worker_session_ref` without bumping `attempt_id`, or reclaims stalled chunk incrementing `attempt_id` (fails closed `CHUNK_OUTPUT_EXISTS_VALIDATE_FIRST` / `CHUNK_HAS_RESUMABLE_SESSION` unless `--force-reclaim`). |
| `slice-window` | `--novel --batch --mode <w2-source\|w3-direct\|w4-semantic\|w4-blind-reader> --out-dir [--chapters \| --chunk]` | Builds deterministic sliced context packs (`w3-direct` emits 6-layer KV-cache `prev_scene_v2` bundle). |
| `diff-master` | `--novel --batch` | Selective `stale` invalidation across `(reviewed_authority_version, live_authority_version]`. |
| `mark-reviewed` | `--novel --batch --chapters --input-sha [--authority-version --spot-checked --audited]` | Records chapter verification (`--spot-checked` valid ONLY in `light_mode + flagged_only`). |
| `mark-hold` | `--novel --batch --chapters --ceo-hold-receipt` | Moves chapters to `hold` and removes from `releasable_chapters`. |
| `mark-posted` | `--novel --batch --range --reader [--ceo-republish-receipt]` | WAL-atomic `CHAPTER_MAP.csv` + `BATCH_STATE.json` `POSTED` byte-span SHA lock. |

## 2. `integrity` (`core/workflow/helpers/integrity.py`)

| Subcommand | Key Flags | Behavior |
|---|---|---|
| `sha256` | `--file [--expect]` | Computes/verifies file SHA-256 (exit `6` on mismatch). |
| `bridge-guard` | `--novel [--edition --bridge-receipt]` | Blocks `UNRESOLVED` source authority without approved receipt (exit `3`). |
| `check-egress-consent` | `--novel --service --files ... [--stage-chunks-dir --write-binding --notebook-id]` | `P0-1` Data-Egress Gate verifying `staging/egress_consent.json` approval, scope, SHA-256, and containment. |
| `verify-w2-delivery` | `--novel --batch --out-dir --delivery-receipt --w2-decisions [--out-zip]` | Validates delivery via active adapter, `lineage_proven`, `master_sha256`, `ceo_lock`, and `w4_watchlist`. |
| `validate-w3-chunk` | `--novel --batch --chunk [--attempt-id]` | Rejects stale attempts (exit `5`), verifies 2-stage target language and 1:1 chapter parity. |
| `merge-w3-direct` | `--novel --batch` | Single-integrator deterministic merge + `newterms_*.tsv` conflict gate (exit `5`). |
| `intake-raw0` | `--novel --batch --raw0 --delivery-id` | 2-Stage Language Verifier (`MASTER_GLOSSARY` + `[...]` exemption, Kanji-in-`ja`), chapter parity, WAL bind. |
| `check-a51` | `--novel --batch` | Enforces `SEMANTIC_VERIFIED` or valid `SPOT_CHECKED` (`semantic_verified=false`), sticky `CONTAMINATED`, and `0 PENDING` W4 queues. |
| `system-stage` / `system-apply` / `system-recover` | `--proposal` / `--patch-id --qa-receipt [--human-review-receipt]` | `P0-3` Tier-3 quiescence across all novels; `.py`/schema/Protected Evaluators stop at `QUEUED_FOR_HUMAN_REVIEW`. |

## 3. `patch` (`core/workflow/helpers/guarded_patch.py`)

| Subcommand | Key Flags | Behavior |
|---|---|---|
| `apply-reader` | `--novel --batch --patch-file [--ceo-override-posted --override-protected-provenance]` | WAL-atomic Reader patch enforcing `expected_before_sha`, `NEGATIVE_KEEP`, `ceo_lock`, `POSTED`, and `E_reverts_fix`. |
| `sync-manual-edit` | `--novel --batch [--baseline]` | `/save-edits`: records manual edits under `user_manual_edit` (`E_reverts_fix`), blocks `POSTED`/heading changes, leaves `NEGATIVE_KEEP` untouched. |
| `commit-deltas` | `--novel --deltas [--batch --stage-context w1\|w2\|w4\|w6 --gate1-approved --no-promotion --ceo-override-posted]` | 7-file Tier-2 WAL commit enforcing W4 Gate-1 / post-close W6 boundary, `DUPLICATE_ARCHIVED_ISSUE_ID`, and Controlled Self-Pruning hard locks. |
| `rollback` | `--novel --delta-id [--batch --ceo-override-posted]` | Key-level inverse rollback respecting `POSTED`, `ROLLOVER_NOT_ROLLBACKABLE`, and `DUPLICATE_ARCHIVED_ISSUE_ID`. |
| `compact-history` | `--novel [--keep-recent --prune-closed-staging --prune-old-exports --apply]` | Strips old snapshots + WAL-atomic `> 100` rollover for 11-col `ISSUES_AND_LESSONS.csv` and Union-Find `WORKFLOW_FEEDBACK_QUEUE.jsonl`. |

## 4. `export` (`core/workflow/helpers/export.py`)

| Subcommand | Key Flags | Behavior |
|---|---|---|
| `w5-export` | `--novel --batch --publish-range --out-dir [--out-zip --publish-format --reader-format --custom-template --maintenance-tier --ceo-override-posted --ceo-republish-receipt]` | Multi-format (`plain_txt`, `markdown`, validated EPUB 3, declarative JSON `custom`), `POSTED` byte guard, Level-3 freeze, honest `verification_level`. |
| `freeze-exports` | `--novel --batch [--reason]` | Freezes verified prior exports (`FROZEN_EXPORT_IMMUTABLE`). |
| `glossary-export` | `--novel [--up-to-chapter --format md\|txt --out]` | `/wiki`: public allowlist only, fail-closed `AMBIGUOUS_FIRST_USE` (exit `3`), filters `first_use <= N`. |

## 5. `radar` (`core/workflow/helpers/radar.py`)

| Subcommand | Key Flags | Behavior |
|---|---|---|
| `scan` | `--novel --batch --out` | Dynamic Unicode `density_factor`, `>20x` runaway, `arinashi`, punctuation/brackets/ellipsis/empty-parens/em-dash, 2-tier capitalization, CJK `亿/億` magnitude, `deprecated_targets[]` + `SOURCE_EXPLICIT_EXCEPTION`, `MANUAL_ALIGN_REQUIRED`. |
| `sweep-family` | `--novel --batch --pattern-file --out` | Read-only Layer-3 family candidate collector with 2–3 context lines. |

## 6. `lint` (`tools/lint_harness.py`)

| Invocation | Key Flags | Behavior |
|---|---|---|
| `python -B untw.py lint` / `python -B tools/lint_harness.py` | `--strict`, `--core-only`, `--root <dir>`, `--scan-archive <whl_or_zip>`, `--json` | Runs deterministic harness sensors `S01..S05` (instruction cap, 0-symlink/case-collision, 5-ADE bridge sync, no global skill shadowing, SPDX & nested-license guard, Python 3.11 AST check, zero-stub & zero-leak filename/content/archive scan). Exits `0` on PASS, `1` on FAIL. |

## 7. `bridges` (`tools/sync_agent_bridges.py`)

| Invocation | Key Flags | Behavior |
|---|---|---|
| `python -B untw.py bridges` / `python -B tools/sync_agent_bridges.py` | `--check`, `--apply` *(mutually exclusive, required)*, `--root <dir>`, `--skip-root-bridges` | Checks (`--check`, exit `0` PASS / `1` FAIL) or regenerates (`--apply`) deterministic subagent wrappers for all 5 ADE targets (`.claude/agents`, `.codex/agents/*.toml`, `.opencode/agents`, `.cursor/agents`, `.github/agents`), validates `.codex/agents/*.toml` lossless syntax via stdlib `tomllib`, preserves user-authored agent files, and enforces `<= 20` lines on thin root bridges (`CLAUDE.md`, `.cursor/rules/untw-core.mdc`, `.github/copilot-instructions.md`). |
