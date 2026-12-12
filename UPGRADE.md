# Upgrading UNTW Safely (`/upgrade`)

UNTW separates **upstream workflow code** from your **private user data** so upgrades never overwrite your stories or personal settings.

## Protected User Data (NEVER Overwritten by Upgrades)
- `novels/<your_novel_id>/` (all sources, glossaries, style guides, batches, and exports; git-ignored except `novels/_template/`)
- `user_config/` (`USER_PREFERENCES.json`, `LOCAL_RULES.md`, `registered_novels.json`, custom user presets under `user_config/presets/`, custom JSON adapters; git-ignored except `user_config/.gitkeep`)

## Upstream Managed Allowlist
Both Git and Release ZIP upgrades cover the exact same tracked upstream paths:
- `.gitignore`, `.gitattributes`, `AGENTS.md`, `CLAUDE.md`, `untw.py`, `harness_surfaces.json`, `pyproject.toml`, `LICENSE`, `NOTICE`, `THIRD_PARTY_NOTICES.json`, `THIRD_PARTY_LICENSES.md`, `README.md`, `START_HERE.md`, `UPGRADE.md`, `CONTRIBUTING.md`, `CHANGELOG.md`
- `.agents/`, `.claude/`, `.codex/`, `.opencode/`, `.cursor/`, `.github/`, `assets/`, `core/`, `docs/`, `presets/`, `tools/`, `novels/_template/`
- `user_config/.gitkeep` (placeholder only; never touches any other file inside `user_config/`)

---

## Upgrading from `v1.4.x` to `v1.5.0`
- **Zero forced migration:** All existing `v1.4.x` / `v1.3.x` / `v1.2.x` novels, glossaries, historical QA ledgers/manifests (preserved read-only), paused batches, and `QUICK_START_*.pdf` guides continue working with zero schema breaks.
- **What's new in `v1.5.0` (Adaptive Harness, Direct CEO Intent, Hybrid Runtime, Inline Notes, Hako Extension & Single Independent QA `ON/OFF`):**
  - **Single Independent QA (`ON/OFF`) & `Q2` Firewall (`batch.py`, `integrity.py`, `export.py`):** Standardized on Single Independent QA (`ON/OFF`; legacy multi-tier review dispatch retired on new `build-review-pkg` with read-only historical compat preserved), added `--independent-qa on|off|auto` (`light_mode` forces `OFF` with fail-closed `LIGHT_MODE_INDEPENDENT_QA_CONFLICT`), honest `verification_level` (`INDEPENDENT_VERIFIED | FULL_SEMANTIC_MAIN_ONLY | SPOT_CHECKED`), anti-waiver `UNRESOLVED_INDEPENDENT_QA_FAIL` + `W3_CONTAMINATED_REQUIRES_FRESH_W4`, and `Q2` `single_qa_adjudication_receipt` firewall hard-banning `OBJECTIVE_DEFECT` overrides (`ADJUDICATION_OBJECTIVE_DEFECT_FORBIDDEN`).
  - **True Multilingual Slang & Profanity Fidelity (`presets/target_languages/*/profile.json`, `_common.py`, `radar.py`, `export.py`, `W2`/`W3`/`W4`/`W5`/`W6`):** Populated script-aware `profanity_policy` (`word_boundary` vs `substring_with_exclusions`) across all 16 target language presets (with `platform_filter_disclaimer` separating stylistic ALL-CAPS from platform filter guarantees), wired non-blocking `explicit_profanity` radar advisories and `explicit_profanity_hits` pre-export warnings with an active Main consumer in `W5_CORRECTION_EXPORT.md`.
  - **Pipeline Efficiency, Scoped Preferences & Volume Stats (`batch.py`, `guarded_patch.py`, `integrity.py`, `validate_schemas.py`):** Fixed `F01` radar unverified-anchor certification, added Compact 1-Record-Per-Line JSON (`W2_SHARED_GLOBAL_TERMS` & `shared_authority_compact.json`), `reduce-staging --stage w4-qa` + `line_anchor` W5 preservation, `commit-deltas --check-only` (`0` disk writes), `allow_paragraph_split` validation, W2 pipe/slash alias sentinel, W3 `< 1%` FP structural advisories, 1-line schema example hints, `batch.py close` `w6_signals_summary`, honest source `volume_stats` (`probe-source` / `check-source`), scoped `prefs-set --scope workspace|novel`, and `F09` substantive chat reporting.

## Upgrading from `v1.4.0` to `v1.4.1`
- **Zero forced migration:** All existing `v1.4.0` / `v1.3.x` / `v1.2.x` novels, glossaries, paused batches, and `QUICK_START_*.pdf` guides continue working with zero schema breaks.
- **What's new in `v1.4.1` (Two-Way Context/Cache Orchestration, Historical Compaction Observability, Opt-In `radar_window_index.json` & Read-Only `reduce-staging --check-only`):**
  - **Streaming Compaction Observability (`context_budget.py`):** Preserves 100% legacy field semantics while adding bounded streaming compaction scan (`--max-scan-bytes`, default `32 MiB`), 4-way state separation (`compactions_observed` / `historical_compaction_detected`, `latest_compaction_*` / `pre_compaction_peak_tokens`, live `idle_seconds` / `projected_total_tokens` / `payload_to_context_ratio`, `compaction_scan_scope: FULL_FILE | BOUNDED_TAIL` + `PARTIAL_SCAN_EARLIER_COMPACTION_UNKNOWN`), and strict `(runtime, model)` grouping in `observed_compaction_ceilings_by_model`.
  - **Opt-In Window Radar Index (`batch.py slice-window --mode w4-semantic --radar <file>`):** Supports contiguous and non-contiguous `--chapters`, emits schema-resilient `radar_window_index.json` (`INDEX_ONLY_NOT_SEMANTIC_SUBSTITUTE`, `radar_source_sha256`, deduped `watchlist_notes`, safe `reader_slice_line` `int | null` across all `coord_mode`s), preserves canonical `radar.jsonl` & `radar.py compact-view`, and hard-blocks `--radar` on `w4-blind-reader` (`BLIND_CONTEXT_CONTAMINATED`).
  - **Read-Only Staging Validator (`batch.py reduce-staging --stage w2|w4 --check-only`):** Reuses existing parser/pin/scope/`TASK_RESULT` validation plus fail-closed `tool_obligations` verification with `0` disk writes (`--out` optional and never written), emitting `verification_level: "SCHEMA_AND_STRUCTURAL_ONLY_NOT_SEMANTIC_PASS"`.
  - **Two-Way Context/Cache Orchestration & 5-ADE Bridges (`AGENTS.md`, stages, subagents, skills, bridges):** Adds 4-action dispatch (`Warm Reuse | Shrink Window | Handoff + Rotate | Parallel Cold`), pipelined scheduling, 3-Branch Post-Compaction Rule, distinct-metrics discipline, continuous warm reuse for `W4 L3` (`w4-failure-family-hunter`), and W2 `|` same-entity-only pipe hygiene synced across all 5 ADE bridges.

## Upgrading from `v1.3.0` to `v1.4.0`
- **Zero forced migration:** All existing `v1.3.x` / `v1.2.x` novels, glossaries (`first_use` preserved 100%), paused batches, and legacy `review_pkg_manifest.json` files continue working cleanly.
- **What's new in `v1.4.0` (P0–P5 Pre-W4 Upgrade, Adaptive `QA2` v2, `context-budget`, Tool Obligations & Surgical Utility Cleanup):**
  - **One-Call `context-budget` & Selection-to-Execution Tool Obligations (`context_budget.py`, `tool_obligations.py`, `untw.py`, `batch.py`, `integrity.py`):** Added read-only `python -B untw.py context-budget` (Main + subagent multi-session inspection in 1 call, clamped tail-read window, honest `effective_cap: null` / `OBSERVED_PROXY`); wired `tool_obligations` into `TASK_RESULT` validation, `reduce-staging` preservation, and `prefs-set --tool-decision` (normalized durable refusals + `--external-ai-preference` + `F12-02` explicit empty `--external-ai-tools` clear + `F12-03` zero-write `prefs-get`); hardened `check-egress-consent --write-binding` with non-destructive same-scope merges and fail-closed `EGRESS_BINDING_SCOPE_CONFLICT`; added `context_budget` + `tool_obligations` import checks to `untw.py diagnose`.
  - **Adaptive Risk-Ranked `QA2` v2, Lossless `radar compact-view` & Exact `term-locus-delta` (`batch.py`, `integrity.py`, `radar.py`):** Upgraded `build-review-pkg --review-topology redteam` with risk-ranked `qa2_waves` (+ optional negative-space sample) and v2 `dual_review_scope` requiring explicit Phase 2a `INDEPENDENT` receipts on both `PASS` and `KEEP` (`100%` legacy compat preserved); added lossless `radar.py compact-view`, $O(N+M)$ `batch.py term-locus-delta`, and non-destructive `w3-next --attach-session` requiring `--chunk` or `--work-order-id`.
  - **Strict Target-Only `w4-blind-reader` & 5-ADE Bridge Parity:** Aligned `w4-blind-reader.md`, `W4_READER_QA.md`, and all 5 generated ADE bridges to strict target-only `reader_blind_slice.txt` (matching `batch.py slice-window --mode w4-blind-reader`, zero `CANON_STYLE.md` / `NEGATIVE_KEEP.jsonl`).
  - **Surgical Removal of `/wiki` & `/compare` (`export.py`, `batch.py`, `assets/untw-workflow-hero.svg`, docs):** Removed retired `glossary-export` (`/wiki`) and `diff-view` (`/compare`) while preserving 100% of `first_use`, `MASTER_GLOSSARY.json`, `/save-edits`, and surgical `POSTED` errata.
  - **Complete Bilingual User Guides (PDF):** Refreshed and expanded complete English (`docs/QUICK_START_EN.pdf`) and Vietnamese (`docs/QUICK_START_VI.pdf`) user guides.

## Upgrading from `v1.2.1` to `v1.3.0`
- **Zero forced migration:** All existing `v1.2.x` novels, verified `W2` deliveries (`agent_direct` or external adapters), and paused batches continue cleanly.
- **Local Owner vs Upstream Maintainer & Runtime Quiescence:** As the **local installation owner**, you own `novels/` and `user_config/` and may run read-only diagnostics (`python -B untw.py diagnose --json`), WAL recovery (`batch resume`), or rollback anytime without waiting for upstream developers. Runtime `/w6` `integrity.py system-apply` always requires `ACTIVE_BATCHES == []` across all novels so agents cannot hot-swap `.py` files mid-batch. For backward-compatible upstream/owner Git upgrades (zero schema breaks, verified via isolated tests), pulling at a clean stage boundary is safe strictly when `0` helper leases and `0` pending WAL intents exist.
- **Proportional Verification:** UNTW's full test suite (`unittest discover -s core/workflow/tests -t .`) runs in `~7–10s`, so keep full discovery enabled for upgrades, `/w6` `system-apply`, and release checks; for routine incident checks without Core edits, run `python -B untw.py diagnose --json` (read-only) before choosing a recovery command. If Python `3.11–3.15` or helper imports fail (Class 0 bootstrap), verify `python --version` and restore tracked Core via Git or clean sibling ZIP extract while keeping `novels/` and `user_config/` intact.

## Path A — Git Checkout Upgrade (Recommended)

1. Verify all active batches are closed or saved cleanly, and check `git status`:
   ```bash
   git status --short
   ```
   If tracked upstream files have local edits, stash or move personal rules into `user_config/LOCAL_RULES.md` first.
2. Pull the latest release tag (recommended for deterministic pinning) or fast-forward `main`:
   ```bash
   git fetch --tags origin
   # Pin to an audited release tag:
   git checkout v<target_version>
   # Or track main directly:
   git pull --ff-only origin main
   ```
3. Verify harness integrity, tests, and reset the offline update reminder cycle after pulling:
   ```bash
   python -B untw.py --version
   python -B untw.py diagnose --json
   python -B tools/lint_harness.py --strict
   python -B tools/sync_agent_bridges.py --check
   python -B -W error::DeprecationWarning -m unittest discover -s core/workflow/tests -t . -v
   python -B untw.py batch prefs-set --mark-update-checked --json
   ```
   *(To disable or customize the zero-network 21-day reminder anytime, run `python -B untw.py batch prefs-set --update-reminder off --json` or `--update-reminder-days <N>`.)*

## Path B — Release ZIP Upgrade (No Git — PC & Mobile-Only Google Drive)

### B1. Recommended: Crash-Safe In-Place Zero-Novel-Copy Upgrade (`untw.py upgrade --zip`)
Works identically on **PC (no Git)** and **Mobile-Only / Hybrid (Google Drive + Gemini Tasks)** without copying your `novels/` directory:
1. Download the official UNTW Release `.zip` from GitHub Releases (on Mobile-Only, upload it to your Drive folder).
2. Preview changes read-only (`0` disk writes):
   ```bash
   python -B untw.py upgrade --zip <path/to/UNTW_release.zip> --check-only --json
   ```
3. Apply the crash-safe journaled in-place upgrade (verifies `SYSTEM_VERSIONS.json`, checks active batches / live helper leases / pending WAL intents, backs up replaced/removed managed files + `SYSTEM_VERSIONS.json`, writes `.tier3_swap_journal.json` before the first live write so any crash recovers via `python -B untw.py integrity system-recover --patch-id <id>`, updates the entire Upstream Managed Allowlist incl. `docs/*`, `assets/*`, `tools/*`, and 5 ADE bridges, and copies **`0` bytes** of `novels/<your_novel_id>/` or `user_config/`):
   ```bash
   python -B untw.py upgrade --zip <path/to/UNTW_release.zip> --json
   ```
4. Verify with `python -B untw.py diagnose --json`, `lint --strict`, `bridges --check`, and `batch prefs-set --mark-update-checked --json`.

### B2. Clean Sibling-Folder Fallback (Class 0 Bootstrap)
1. If Python cannot start `untw.py upgrade --zip`, extract the new release ZIP into a fresh sibling folder (e.g., `UNTW_vNext/`).
2. Copy ONLY your protected `novels/<your_novel_id>/` directories and `user_config/` files into the fresh folder.
3. Verify with Step 3 of Path A before retiring the old folder.

## Controlled Preset Refresh (Opt-In for Existing Novels)

Existing seeded novels keep their frozen `NOVEL_PROFILE.json#effective_config` across upgrades (`zero live-link`). New preset improvements automatically apply to future `/new` projects without breaking ongoing novels.

To apply updated style/preset improvements selectively to future batches of an existing novel:
1. If migrating a pre-`v1.1.0` novel, seed its baseline snapshot first: `python -B untw.py batch init-preset-snapshot --novel <id>`
2. Refresh future-only `CANON_STYLE.md`, `DOMAIN_ERRORS_AND_LORE.md`, and `NOVEL_PROFILE.json#effective_config` atomically via `guarded_patch.py commit-deltas --novel <id> --deltas <file> --stage-context preset-refresh` (rollback-safe; never touches locked `CHAPTER_MAP`, `MASTER_GLOSSARY`, or `NEGATIVE_KEEP`).
