# Changelog

## 2.1.12 (2027-01-02)

- W2 reader previews retain evidence, variants and relationships. W4 reports distinguish substantive edits, exceptions and retained wording.
- Updated source and relay guidance, author note handling, magnitude checks and context-sensitive examples for four source languages.
- For Vietnamese publication, split Hako TXT by chapter count, exchange chapter packages and import inventories from the standalone Hako Studio extension.

## 2.1.11 (2026-12-31)

- W3 picks up `newterms.tsv` beside the assigned translation. Merge highlights rare signals and points to the full list.
- Fix `glossary-query --text-file`. W4 locates missing terms, flags dialogue by quote style and shortens frequent word samples while keeping a real location.
- W6 checks evidence by ID and scene. Refresh the Gemini Tasks Saved Skill for isolated writes and missing callbacks.

## 2.1.10 (2026-12-30)

- W2 QA reads final decisions across all branches. Use `reduce-staging --stage w2-qa` for long or sparse decisions and `web_root_count` to assign research. Track split and dropped aliases without editing originals.
- Review misleading locks in context, surface CAST from both texts at W4, resume interrupted work and preserve scenes around horizontal bars during export. Core only.

## 2.1.9 (2026-12-30)

- Added novel foundation generation tracking (`PROJECT_FOUNDATION_GEN = 1` and optional `NOVEL_PROFILE.json#foundation_gen` on v1/v2 schemas, recorded only after completing `NEW` or `Part 2B`), extended `diagnose` and `pending_upgrades` (`current_foundation_gen`, `foundation_review_novels`, `open_batches`, `master_version`, `foundation_gen`, `lifecycle_status`) using a single shared per-novel read pass without duplicate reads and lazy `_post_check` fallback.
- Upgraded the E2E private project refresh flow in `UPGRADE.md`: reopen the updated `UPGRADE.md` after real Core upgrades and on explicit upgrade/`NOOP` requests while pending novel work remains; aligned `Part 2B` with current craft standards (3-layer addressing, 3rd-person protagonist pronoun anchors, removing legacy no-spoiler rules, honoring `user_config/presets/` guide priority over bundled `presets/` with frozen `effective_config`, separate same-turn opt-in consent for selective `CAST_RELATIONS.json` fixes with the `--id` preview-only warning, zero-content-edit stamp fast path, crash-safe write order writing `NOVEL_PROFILE.json` last, `2A → 2B` chaining, and `Part 2C` copy-based rollback). Keeps post-`REVIEW` QA for interpretive `v1` migration and **pre-write** review for `v2` content edits.

## 2.1.8 (2026-12-30)

- Clean a source before project creation. On PC `publish pull` downloads your own story via your signed-in Hako session, replacing public downloads. Resume downloads, publish inline notes, edit a specific occurrence and export EPUB with cover and author.
- Align W2 proposals, resume W3 merges and refine W4 warnings and grouped edits. Resolve CAST edge IDs to active names/genders (preferring scene matches), deduplicate `CEO_LOCK`, show name/gender/`remark` snippets and dropped-field warnings in `patch relation` previews, and refine Vietnamese addressing craft and stage rules. Core only. After updating, reopen the updated `UPGRADE.md`. Keep migration opt-in and post-`REVIEW`. Profile refresh retains **pre-write** review.

## 2.1.7 (2026-12-29)

- Attach reasons to the reader report after blind review with `batch render-report`. Group recurring hits without losing locations.
- All four `patch` commands return compact JSON even without `--json`. Use `--full-output` for complete data. `verify-w2-delivery` can return `OK_WITH_WARNINGS` with exit code 0.
- Verify empty Hako inventories, pace chapter downloads adaptively and drop orphan end separators in Hako and EPUB. Improve source probes, EPUB imports and Vietnamese quantity checks.
- Clarify research, dialogue, session recovery and parallel review. Core only. Keep frozen presets.
- After a real Core upgrade, reopen the updated `UPGRADE.md`. For approved novel changes, keep post-`REVIEW` QA for interpretive v1 migration and **pre-write** QA for v2 profile refreshes.

## 2.1.6 (2026-12-29)

- Refine Japanese, Korean, English and Chinese translation into Vietnamese. Resolve reading guides separately from W3 input hashes and keep Native source-blind.
- Correct target brief guidance, number checks, heading detection, ruby readings, apostrophes and author-note stripping. Keep existing preset snapshots. See `UPGRADE.md` before upgrading with an issued W3 chunk.
- After a real Core upgrade, reopen the updated `UPGRADE.md`. For approved novel changes, keep post-`REVIEW` QA for interpretive v1 migration and **pre-write** QA for v2 profile refreshes.

## 2.1.5 (2026-12-29)

- Restructured `UPGRADE.md` into two parts: a release-specific Project Delta (`v2.1.2 → v2.1.3–2.1.5`) and a Permanent General Guide covering `v1 → v2` migration (post-`REVIEW` independent verification + `--patch-file` full-replacement `NO-LOSS` contract in `CLI_INTERFACE.md`) and older `v2` foundation profile refreshes (**pre-write** independent review, bundled `presets/` method reference keeping `user_config/` untouched, two-scene contrast checks in the target book, sources and Readers strictly read-only).
- After a real Core upgrade succeeds, reopen the updated `UPGRADE.md` (`## After the upgrade`; from the verified hydrated sandbox on Drive B) to ask once for undecided books.
- Distilled and aligned craft/preset guidance (`W2`–`W4`, `RARE_CASE_INDEX.md`, `zh`/`ja` source guides, `vi`/`ar`/`de`/`hi`/`ru` target guides, `generic_prose`/`light_novel_isekai_litrpg`): added source-error vs. character-intent arbitration, unified the `senses[]` + `usage_note` polysemy contract, replaced premature gender-locking imperatives with evidence-based agreement checks, adopted function-first punctuation/bracket reading, and scrubbed identifiable examples into synthetic cases.

## 2.1.4 (2026-12-29)

- NEW tries book-specific settings before independent source review. One reviewer combines both tasks when only one model tier or one call is available.
- W6 checks Profile, Canon and Domain together in the existing review when any of the three changes.

## 2.1.3 (2026-12-28)

- NEW uses independent scene checks and one foundation review. Source probes flag repeated blocks and locate short chapters.
- W2 separates lookup needs from missing translations. W4 preserves usage notes. Export keeps the original chapter if filtering could erase the entire body.
- Fast Hako reconciles queued groups, moves multiple chapters and inserts multiple images into one chapter. Check settings with `publish admin doctor --json`.

## 2.1.2 (2026-12-27)

- **Batch translation.** After source and terminology review, translate the agreed chapters in parallel using each scene and the novel’s voice. Existing batches remain resumable.
- **Reader review.** Smaller reading packets preserve scoped terms, relationship cues and protected passages. Reviewers get more context around estimated source matches.
- **Editing.** Patch JSON defaults to 32 KiB or less. Use `--full-output` for full details. Skipped headings, long notes and large style guides are flagged. Windows waits up to 15 seconds for a transient extra file link to clear.

Gemini Tasks users should refresh the UNTW Saved Skill and use the matching CORE_HYDRATION.zip.

## 2.1.1 (2026-12-27)

- **Reader review.** Each recurring issue has one owner. Delta review uses the latest checkpoint and revisits affected cases. When the draft changes after sign-off, acceptance produces an updated report for the delivered Reader.
- **Terminology and delivery.** Flag review notes in glossary entries and scoped usage, check relationship IDs against roles and chapter ranges, and catch clear editorial or OCR labels before delivery. Manual drafts can still enter review for correction.
- **Fast Hako.** Pace requests using server limits, refine multi-edit handling and check the public table of contents after publishing.

Gemini Tasks users should refresh the UNTW Saved Skill and use the matching CORE_HYDRATION.zip.

## 2.1.0 (2026-12-26)

UNTW 2.1.0 streamlines the W1–W6 workflow, cuts redundant context overhead, and unifies fast publishing and safer project upgrades.

- **Single direct translation path:** Retires external translation adapters and redundant bundle packaging; translates directly with an optional 5-chapter sample while still accepting ready drafts supplied by the user.
- **Fast Hako publishing & automatic image hosting:** Unifies `map`, `push`, `edit`, and `admin` over direct session requests with cross-volume mapping, single-session multi-spot/multi-chapter editing (`--replace-all`, `--edits-file`, `1 GET + 1 POST` per chapter), post-push public TOC lag tolerance, and optional free ImgBB image uploads (with a 2-step key setup guide when unset).
- **Leaner payloads & streamlined independent review:** Window slicing and review packaging emit direct reading parts by default (skipping duplicate full JSON), independent reviewers default to balanced tier with fresh single-reviewer delta checks, and batch closure cleans leftover staging artifacts.
- **Safer upgrades & novel lifecycle:** Adds optional `lifecycle_status` (`active`, `completed`, `archived`) so finished books pause periodic upgrade reminders, plus backed-up cleanup of retired config keys. Refresh your UNTW Saved Skill if you use Gemini Tasks.

## 2.0.3 (2026-12-26)

Flags missing paragraph breaks, reduces false alarms for nested dialogue and previews relationship edits before writing. Reviewers check term identity across changed packets and distinguish exact reader-requested formatting edits from changes in meaning. The optional address_style preference applies to user communication. No project migration is required.

## 2.0.2 (2026-12-25)

Scoped independent review, W6 review before closure, fewer false bracket alerts and improvements to TXT, Hako reading and session recovery. Refresh your UNTW Saved Skill.

## 2.0.1 (2026-12-25)

Clarified translation guidance for numbers, names, repetition and incomplete sources. Gemini Tasks now distinguishes project Skills and tracks each Drive replacement. Refresh your UNTW Saved Skill.

## 2.0.0 (2026-12-24)

UNTW 2.0.0 is a major redesign. The upgrade backs up and retires superseded workflow files and refreshes new-novel templates while leaving your novels untouched. You can still make small edits or export a finished novel immediately. After the upgrade, choose which novels to organize now or wait until you resume translation. The assistant backs up each selected novel, organizes its glossary and notes, and requests an independent review. Names, forms of address and existing translations stay intact.

> “Upgrade UNTW to 2.0.0, back up and remove only the superseded workflow files I haven’t edited.”

From 1.5.13, the assistant follows [the transition procedure](UPGRADE.md) from the verified new release before replacing Core.

## 1.5.13 (2026-12-24)

Source-linked QA, pooled terminology research, dialogue checks, W6 review, verified one-step upgrade and weekly reminders.


## Project versioning

Each compatible release increments Z in X.Y.Z through 10. The sequence is 2.0.9, 2.0.10, then 2.1.0. A backward-compatible architectural generation may advance Y earlier. Reset Z to zero whenever Y advances. Increase X only for a breaking redesign or a required data migration, resetting Y and Z to zero.

UNTW retains its **3-Tier Release Cadence**.
1. **Tier 1 (Same-Day Hotfix):** Data loss, `POSTED` protection, crash recovery, or security fixes.
2. **Tier 2 (Short-Batch Feature Release):** Major workflow capabilities, new adapters, or language engines after full QA.
3. **Tier 3 (Scheduled Maintenance):** Minor polish, documentation sync, and community presets.

## [1.5.12] - 2026-12-23 — Candidate

- Read long assignments in verified parts, preserve older assignments and flag unresolved terms in the current window.
- Keep independent review anchors intact. Check exported chapter boundaries, delivery paths and leftover transaction stages.
- Add a one-page guide to choosing models, changing chats and resuming work.

## [1.5.11] - 2026-12-22 — Candidate

- Protect unresolved terms, identify W4 input snapshots and flag mixed quotation styles and potentially stale exports.
- Clarify W3 handoff, independent review, Google Docs previews and verified split-export ZIP delivery.

## [1.5.10] - 2026-12-21 — Candidate

- Handle read-only Windows staging folders and desktop.ini during cleanup. Wait for temporary upload links to clear before accepting a file.
- Recover using the journal name or its exact reported relative path. Keep unrelated files and ambiguous transactions on hold.
- Improve long W4 edit reports, handoff coverage and post-review corrections. Ignore raw_sources/ in Git.

## [1.5.9] - 2026-12-21 — Candidate

- Keep rollback evidence on conflicts, tolerate transient extra links on Windows and handle ordinary desktop.ini files in owned transaction folders.
- Carry approved style, chapter anchors and term review coverage across handoffs. Dispatch related chunks together while retaining their individual records.
- Localize book and chapter artwork on demand. Preserve original files and check image placement before publication.

## [1.5.8] - 2026-12-20 — Candidate

- Preserve explicit glossary provenance, report sliced review scenes and reject bare-space sweeps.
- Clarify Direct handoff, seam review, context budgets and illustration placement.
- Hako can list volumes and reuse a session for approved packets in one volume. Stop on drift or uncertain writes.
- Match annotated Japanese terms on the original source and narrow Vietnamese heading detection.

## [1.5.7] - 2026-12-20 — Drive saves and Reader checks

- Gemini Tasks transfers changed files by URI and verifies all temporary copies before replacing originals. Update the saved Skill on each account.
- Detect interrupted Reader saves, accidental adjacent copies and ambiguous KEEP anchors. Review terminology independently and read the entire target in short slices.
- Preserve contextual guidance, clear aliases explicitly, check a W3 candidate without recording it and report actual package sizes.

## [1.5.6] - 2026-12-19 — Gemini Tasks and terminology review

- Resume from saved decisions, hand off work across separate sandboxes and deliver long reports without forcing Canvas.
- Revisit known source defects and check compound names in context. Flag missing sense notes and adjustment IDs without hiding conflicting translations.

## [1.5.5] - 2026-12-19 — External translation handoff

- Correct AiNiee exclusions and LinguaGacha literal preservation. Check missing entries, skip conflicting post-replacements and flag GalTransl syntax risks.
- Reuse per-book custom mappings at W2. Explain how to handle changed imports without modifying verified bundles.
- Check historical names against active source and target spans. Treat uncertain paragraph alignment as advisory.

## [1.5.4] - 2026-12-19 — Dialogue continuity and CLI usability

W2–W6 now carry forward address and narrative viewpoint when characters return. Read-only `publish inspect --novel` uses unambiguous Hako ledger values. Successful sync/manage operations remember the category. After RAW0 and full chunk validation, `batch resume --json` shows counts. Add `--verbose` for the original full response.

## [1.5.3] - 2026-12-19 — ZIP upgrade and Gemini Tasks

The ZIP updater now preserves local workspace settings while updating the version. Eleven more distribution files have baseline hashes. From 1.5.2 use the verified new launcher with `--workspace` and a clean matching `--base-dir`. Without a clean base, use a fresh sibling folder. See [UPGRADE.md](UPGRADE.md) for the transition and Drive checks.

## [1.5.0] - 2026-12-11 — Single Independent QA (`ON/OFF`), `Q2` Objective-Defect Firewall, True Multilingual Slang & Profanity Fidelity, Scoped Preferences & Pipeline Efficiency

- Publish and maintain Hako chapters, volumes and notes on PC through native HTTP forms. Preview a selection once, verify the result by ID and stop on uncertain submissions.
- Transfer a verified publishing bundle from Gemini Tasks to PC, create up to 20 chapters per text upload and update selected mapped chapters without reposting the book.
- Improve scoped QA, terminology checks and the bilingual guides for phone, desktop and hybrid use.

### Added & Upgraded
- **Single Independent QA (`ON/OFF`) & `Q2` Objective-Defect Firewall (`batch.py`, `integrity.py`, `export.py`, `BATCH_STATE.schema.json`, `QA_LEDGER.schema.json`):** Retired active `QA2` / `redteam` dispatches (`QA2_RETIRED` in `build-review-pkg`; 100% read-only historical QA2 compat preserved in `check-a51`), added `--independent-qa on|off|auto` (`light_mode` forces `OFF`, rejecting `--independent-qa on` with `LIGHT_MODE_INDEPENDENT_QA_CONFLICT`), propagated honest `verification_level` (`INDEPENDENT_VERIFIED | FULL_SEMANTIC_MAIN_ONLY | SPOT_CHECKED`), enforced anti-waiver `UNRESOLVED_INDEPENDENT_QA_FAIL` and `W3_CONTAMINATED_REQUIRES_FRESH_W4`, added `Q2` `single_qa_adjudication_receipt` allowing CEO adjudication ONLY for `CANON_OR_STYLE_JUDGMENT | SOURCE_AUTHOR_TYPO` (`1..2` rounds, preserving original QA `FAIL` verbatim, stamping `adjudicated_subjective_exception: true`) while hard-banning `OBJECTIVE_DEFECT` (`ADJUDICATION_OBJECTIVE_DEFECT_FORBIDDEN`), and strengthened W6 Tier-3 `SELF_REVIEW` CEO signoff to bind exact `(patch_id, candidate_bundle_sha256)`.
- **True Multilingual Slang & Profanity Fidelity (`presets/target_languages/*/profile.json`, `_common.py`, `radar.py`, `export.py`, `W2`/`W3`/`W4`/`W5`/`W6`):** Added script-appropriate `profanity_policy` (`word_boundary` for `ar, de, en, es, fr, hi, id, it, pt, ru, tr, vi`; `substring_with_exclusions` for `ja, ko, th, zh`) across all 16 target presets with `platform_filter_disclaimer` distinguishing stylistic ALL-CAPS from platform filter evasion; wired policy-driven `explicit_profanity` radar advisories and non-blocking `explicit_profanity_hits` pre-export warnings with an active Main consumer in `W5_CORRECTION_EXPORT.md`.
- **Pipeline Efficiency, Scoped Preferences, Volume Stats & Substantive Reporting (`batch.py`, `guarded_patch.py`, `integrity.py`, `validate_schemas.py`, `COMMUNICATION_PROTOCOL.md`):** Added Compact 1-Record-Per-Line JSON for `W2_SHARED_GLOBAL_TERMS` and `shared_authority_compact.json`, `reduce-staging --stage w4-qa` + `line_anchor` W5 preservation, read-only `commit-deltas --check-only` (`0` disk writes / `0` locks), `allow_paragraph_split` multiline guard in `guarded_patch.py`, W2 pipe/slash alias advisory, `< 1%` FP W3 advisories (`W3_ODD_DOUBLE_QUOTE_ADVISORY`, `W3_TRAILING_BRACKET_TRUNCATION_ADVISORY`, `W3_LARGE_PARAGRAPH_DELTA_ADVISORY`), 1-line schema example hints on top-level validation errors, non-blocking `w6_signals_summary` on `batch.py close`, honest source `volume_stats` on `probe-source`/`check-source`, scoped `prefs-set --scope workspace|novel` (`--default-independent-qa`, `--no-ask-lane`, `--no-ask-qa`), Q3 Workload-Aware Warm-Reuse guidance, and `F09` Substantive Chat Reporting.

### Fixed & Hardened
- **`F01` Radar Window Anchor Safety (`core/workflow/helpers/batch.py`):** Separated file-level provenance SHA checks from per-row verification in `_build_radar_window_index` so legacy rows lacking both `detail.line_text` and verified provenance SHA fail closed on mismatched context and honestly emit `reader_slice_line: null, anchor_unverified: true` instead of certifying from neighboring `context_sentences`.
- **W3 Newterms Merge Summary & Early W4 Triage (`integrity.py`, `W4_READER_QA.md`):** Added `novel_id`, `term_count`, and `recurring_or_conflicting_newterms` to `w3_newterms_merged.json` and wired Step 0b early triage in `W4_READER_QA.md`.

## [1.4.1] - 2026-12-11 — Two-Way Context/Cache Orchestration, Historical Compaction Observability, Opt-In `radar_window_index.json` & Read-Only `reduce-staging --check-only`

### Added & Upgraded
- **Historical Compaction & Idle Observability (`core/workflow/helpers/context_budget.py`):** Added streaming bounded compaction scan (`--max-scan-bytes`, default `32 MiB`) preserving 100% legacy field semantics while adding 4-way state separation (`compactions_observed` / `historical_compaction_detected`, `latest_compaction_*` / `pre_compaction_peak_tokens`, live `idle_seconds` / `projected_total_tokens` / `payload_to_context_ratio`, `compaction_scan_scope: FULL_FILE | BOUNDED_TAIL` + `PARTIAL_SCAN_EARLIER_COMPACTION_UNKNOWN`) and strict `(runtime, model)` grouping in `observed_compaction_ceilings_by_model`.
- **Opt-In Window Radar Index & Non-Contiguous Slicing (`core/workflow/helpers/batch.py`):** Upgraded `slice-window` to accept non-contiguous `--chapters` selections via `parse_chapter_selection`, added `--radar <radar.jsonl>` on `w4-semantic` emitting schema-resilient `radar_window_index.json` (`INDEX_ONLY_NOT_SEMANTIC_SUBSTITUTE`, `radar_source_sha256`, deduped `watchlist_notes`, safe `reader_slice_line` `int | null` across all `coord_mode`s, snippets `<= 100` chars, priority ordering), preserved canonical `radar.jsonl` and `radar.py compact-view`, and hard-blocked `--radar` on `w4-blind-reader` (`BLIND_CONTEXT_CONTAMINATED`).
- **Read-Only Staging Validator (`core/workflow/helpers/batch.py`):** Added `reduce-staging --stage w2|w4 --check-only` reusing existing parser/pin/scope/`TASK_RESULT` validation plus fail-closed `tool_obligations` verification with `0` disk writes (`--out` optional and never written), emitting `verification_level: "SCHEMA_AND_STRUCTURAL_ONLY_NOT_SEMANTIC_PASS"` and `input_sha256s`.
- **Two-Way Context/Cache Orchestration Contracts & 5-ADE Bridges (`AGENTS.md`, stages, subagents, skills, `CLI_INTERFACE.md`, 5 ADE bridges):** Codified 4-action dispatch (`Warm Reuse | Shrink Window | Handoff + Rotate | Parallel Cold`), pipelined scheduling, 3-Branch Post-Compaction Rule, distinct-metrics discipline, continuous warm reuse for `W4 L3` (`w4-failure-family-hunter`), and W2 `|` same-entity-only pipe hygiene synced across all 5 ADE bridges (`0` drift).

## [1.4.0] - 2026-12-11 — P0–P5 Pre-W4 Upgrade: `context-budget`, Tool Obligations, Adaptive `QA2` v2, Lossless `radar compact-view`, Strict Blind Reader & Surgical `/wiki`+`/compare` Removal

### Added & Upgraded
- **One-Call `context-budget` CLI (`core/workflow/helpers/context_budget.py`, `untw.py`):** Pure-stdlib read-only occupancy & workload estimator (`python -B untw.py context-budget`) supporting Main + subagents in one call via bounded tail reads (clamped strictly at `max_tail_bytes`), explicit `disjoint`/`subset` cache semantics, honest `effective_cap: null` (`OBSERVED_PROXY`), and zero mtime guessing or network calls.
- **Selection-to-Execution Tool Obligations & Preference Fixes (`core/workflow/helpers/tool_obligations.py`, `batch.py`, `validate_schemas.py`, `TASK_RESULT.schema.json`, `USER_PREFERENCES.schema.json`):** Added fail-closed `selected_tools` / `tool_omission_rationale` / `tool_receipts` validation (rejecting `--version`/list/self-authored `"USED"`, enforcing verified local/connector artifacts and trusted `EGRESS_REQUIRED_TOOLS` `primary_verified`), preserved tool-obligation fields through `batch.py reduce-staging`, and fixed `F12-02` (explicit empty `--external-ai-tools` clears list) and `F12-03` (`prefs-get` creates zero dirs) plus `--external-ai-preference` and alias-normalized `--tool-decision` durable refusals.
- **Adaptive Risk-Ranked `QA2` (`2_PRIMARY_PLUS_REDTEAM` v2), `radar compact-view`, `term-locus-delta` & `w3-next --attach-session` (`batch.py`, `integrity.py`, `radar.py`):** Added risk-ranked `qa2_waves` + optional neutral negative-space sampling + v2 `dual_review_scope` requiring explicit Phase 2a `INDEPENDENT` receipts on both `PASS` and `KEEP` (`100%` legacy compat preserved); added lossless `_radar_compact_v: 1` `radar.py compact-view` (`--chapters`, `--expand`, in-place overwrite guard), $O(N+M)$ line-indexed `batch.py term-locus-delta`, and non-destructive `w3-next --attach-session` requiring explicit `--chunk` or `--work-order-id`.
- **Complete Bilingual User Guide PDFs (`docs/QUICK_START_EN.pdf`, `docs/QUICK_START_VI.pdf`):** Delivered refreshed, complete English and Vietnamese user guides inheriting all prior guidance and aligned with `v1.4.0`.

### Fixed & Hardened
- **Strict Target-Only `w4-blind-reader` & 5-ADE Bridge Alignment (`w4-blind-reader.md`, `W4_READER_QA.md`, 5 ADE bridges):** Aligned `w4-blind-reader` contract and all 5 generated ADE bridges strictly to `reader_blind_slice.txt` (matching `batch.py slice-window --mode w4-blind-reader`, zero `CANON_STYLE.md` / `NEGATIVE_KEEP.jsonl`).
- **Non-Destructive `check-egress-consent --write-binding` & `diagnose` Import Parity (`integrity.py`, `untw.py`):** Preserved `remote_sources`, `query_receipts`, `archived_bindings`, and extension keys across same-scope re-bindings while failing closed (`EGRESS_BINDING_SCOPE_CONFLICT`, exit `5`) on cross-scope overwrites; added `context_budget` and `tool_obligations` checks to `untw.py diagnose`.

### Removed
- **Surgical Removal of `/wiki` (`export.py glossary-export`) and `/compare` (`batch.py diff-view`):** Removed retired utilities and updated `assets/untw-workflow-hero.svg` and active docs/CLI/tests while preserving 100% of `first_use`, `MASTER_GLOSSARY.json`, `/save-edits`, and surgical `POSTED` errata.

## [1.3.0] - 2026-12-10 — Dual-QA Red-Team Parity, Scene-Scoped Authority, `O(1)` Continuity Digest, JSON/XML Adoption & 5-Class Recovery

### Added
- **Read-Only `untw.py diagnose` & Unified 5-Class Incident Recovery (`untw.py`, `COMMUNICATION_PROTOCOL.md`, `START_HERE.md`, `UPGRADE.md`, `AGENTS.md`):** Added zero-write, zero-lock `python -B untw.py diagnose [--novel <id>] [--workspace <path>] [--json]` verifying Python `3.11–3.15`, `core/WORKSPACE.json`, all 5 helper imports, `SYSTEM_VERSIONS.json`, pending Tier-3 journals, `ACTIVE_BATCHES.json` schema, and `intent_*.json` WAL intents; documented the 5-Class Incident Recovery framework (`Class 0` pre-helper bootstrap fallback through `Class 4` sanitized bug report), local installation owner vs upstream maintainer clarity, and proportional verification (preserving UNTW's fast `~7–10s` full `unittest discover`).
- **2-Phase `2_PRIMARY_PLUS_REDTEAM` Dual QA & Q1 Main Adjudication (`integrity.py`, `batch.py`, `QA_LEDGER.schema.json`, `W4_READER_QA.md`, `independent-qa-reviewer.md`, `W6_LEARNING.md`):** Added `--review-topology auto|single|serial|disjoint|redteam` and `--expected-reviewers 1|2` to `build-review-pkg` (`redteam` requires `expected-reviewers=2`), separated `INDEPENDENT` (Phase 2a blind) from `REDTEAM_CHALLENGE` (Phase 2b non-blind) per `(finding_id, session_id)` in `check-a51` so Phase 2b can never self-close or erase Phase 2a, added strict live-SHA CEO Q1 `adjudication_receipt` anti-waiver enforcement, evidence-bound `session_id` credit for `expected_reviewers >= 2`, and synced explicit same-run `independent-qa-reviewer` + high-blast-radius Red-Team routing in `W6_LEARNING.md`.
- **Lossless Scene-Scoped Review Authority (`batch.py build-review-pkg --authority-scope scene|chapter`):** Default `scene` mode combines paragraph-index ratio and cumulative character-position ratio mapping around item lines with a full-chapter `SOURCE_CLEAN` safety net for `ceo_lock` terms, `w4_watchlist`, and `NEGATIVE_KEEP`, falling back automatically to `chapter` whenever line coordinates are missing or out of range (plus on-demand `glossary-query` escape hatch).
- **`O(1)` Provisional Newterms Digest & Recurring/Conflicting Newterm Summary (`batch.py`, `integrity.py`):** Replaced `O(N)` `provisional_newterms_pins` arrays in `slice-window --mode w3-direct` manifests with canonical `O(1)` `provisional_newterms_digest_sha256` (`provisional_newterms_pinned_up_to`, `provisional_newterms_pinned_count`), emitted deterministic `recurring_or_conflicting_newterms` from `merge-w3-direct`, and documented flexible Warm-Cache Multi-Window W2 reuse (`0` hardcoded counts).
- **Arbitrary JSON/XML Project Adoption Structural Sniff & Multiline `NEGATIVE_KEEP` Reindex Warnings (`batch.py`, `guarded_patch.py`, `NEW.md`, `novels/_template/CANON_STYLE.md`):** Extended `scan-adoption-inputs` with stdlib-only, XXE-safe (`<!DOCTYPE`/`<!ENTITY` rejected) structural inspection of arbitrary `.json` and `.xml` glossaries and continuity exports mapped strictly into existing `MASTER_GLOSSARY.json`, `CANON_STYLE.md` (`S01` `Chapter Range` + explicit shift-trigger rule), and `DOMAIN_ERRORS_AND_LORE.md` (`0` parallel DBs); added `line_count_changed` + `reindexed_negative_keep_warnings` to `guarded_patch.py apply-reader`.
- **Updated Bilingual Quick Start PDFs:** Refreshed both `docs/QUICK_START_EN.pdf` and `docs/QUICK_START_VI.pdf`.

### Fixed & Hardened
- **`F02` Order-Independent Cross-Session Blocking & `RAW0`/`SOURCE`/`delivery_receipt` Parity (`integrity.py check-a51`):** Closed `rsha=None` `HOLD`/`FAIL`/`REJECT` bypasses across sessions, added two-pass `blocking_level` (`C -> A/B`) capture, and added fail-closed `RAW0.txt`, `SOURCE_CLEAN.txt`, and pinned `delivery_receipt_relpath` (`file_shas`, `master_sha256`, `source_clean_sha`) verification compatible with both `agent_direct` and all external adapters.

## [1.2.1] - 2026-12-09 — `W3_DIRECT` `2×` Static Prefix Fix & `E05` Pre-Dispatch Anti-Duplication (`W2/W3/W4`)

### Fixed
- **`W3_DIRECT` `2×` Static Prefix Duplication (`core/workflow/helpers/batch.py`, `core/workflow/adapters/agent_direct.py`):** Fixed `_clean_style_for_w3_prefix` and `slice-window --mode w3-direct` double-injecting `CANON_STYLE.md`, `build_target_language_guidance()`, and `# CAST - CHARACTER GENDERS` when reading `W3_DIRECT_BRIEF.md` deliveries; normalized `style_text` EOL to LF in `AgentDirectAdapter.serialize_delivery`.
- **`W2` `pending-terms` Ghost Fragments & Traditional CJK Stopwords (`batch.py`):** Masked known `MASTER_GLOSSARY.json` terms (`source` + `source_variants`) longest-match first before token extraction and excluded Simplified + Traditional CJK grammatical stopwords without impacting non-CJK languages.

### Added & Optimized
- **Pre-Dispatch `W2`/`W4` Adaptive Wave Handoff & Deterministic `reduce-staging` (`batch.py`, `W2`/`W4` contracts & briefs):** Added read-only `batch.py reduce-staging --stage w2|w4` preserving 100% of `covered_scope`, `task_results`, `chapter_done`, `radar_keep`, competing proposals, distinct loci, and advisory-only `possible_family_alias_clusters` (`advisory_only_never_auto_merge: true`); added source-filtered `--provisional <json>` (`w2-source`, `PROVISIONAL_READ_ONLY_NOT_CEO_LOCK`, scope + `authority_sha256` validated fail-closed) and non-blind `--wave-hints <json>` (`w4-semantic`, hard-blocked `BLIND_CONTEXT_CONTAMINATED` on `w4-blind-reader`); documented Adaptive Waves + grouped `needs_research: true` resolution in `W2_TERMINOLOGY.md`/`w2-glossary-miner.md` and non-blind diagnosis reuse + early `sweep-family` shift-left in `W4_READER_QA.md`/`w4-chunk-semantic-reviewer.md`/`w4-failure-family-hunter.md`.
- **Poka-Yoke `W4` `RAW0 == Reader` Dedup & Compact `W2` Slicing (`batch.py`):** `slice-window --mode w4-semantic` stamps `raw0_identical_to_reader` + `raw0_slice_sha256` in `slice_manifest.json` and emits `raw0_slice.txt` ONLY when `RAW0 != Reader`; `slice-window --mode w2-source` emits compact high-signal `MASTER_GLOSSARY_slice.json` (and compact SHA-scoped `W2_SHARED_GLOBAL_TERMS_<sha12>.json` with `--shared-global`; full records via `glossary-query`).
- **`W3_DIRECT` Relevant `provisional_newterms` Filtering & `--shared-global` Docs (`batch.py`, `W3_DIRECT_TRANSLATION.md`):** Filtered rendered `provisional_newterms` in `w3-direct` packs to terms matching `source + next_head` plus the immediately preceding validated chunk (retaining 100% SHA pins in `provisional_newterms_pins`), and documented `--mode continuous_work_order` + `--shared-global` right in `W3_DIRECT_TRANSLATION.md`.
- **Upgrade Governance Clarity (`untw-safety-invariants.md`, `UPGRADE.md`):** Preserved strict `ACTIVE_BATCHES == []` runtime quiescence inside `W6` `integrity.py system-apply` while clarifying clean-stage-boundary upstream/owner Git upgrades (`0` live helper leases, `0` pending WAL intents).

## [1.2.0] - 2026-12-09 — Bounded Continuous Execution (`G08`), Cold-Shelf (`G12`), Two-Scope `POSTED` Errata & Adapter Hardening

### Added
- **Bounded Continuous Execution (`G08`) & `build-review-pkg`:** Ported `--mode continuous_work_order` / `--work-order-id` (`w3-next` shared static prefix per Work Order), `batch.py w3-record` (attempt-scoped tracking + `continuity_pin`), `integrity.py validate-w3-chunk --check-only` (read-only worker gate), `slice-window --shared-global` (`W2_SHARED_GLOBAL_TERMS.json`), and `batch.py build-review-pkg` (enforcing `<= 2` concurrent independent W4 reviewers with lossless `raw0` deduplication).
- **Trigger-Driven Cold-Shelf (`G12`):** Added language-neutral [presets/RARE_CASE_INDEX.md](presets/RARE_CASE_INDEX.md) with explicit `NEVER_COLD_SHELF` safety boundary.
- **Two-Scope Surgical `POSTED` Errata & Opt-In Browser Publish Docs (`W5`):** Added read-only `radar.py sweep-posted` & `sweep-family --posted-history` for Scope-2 historical checks; added automatic pre-edit snapshots under `history/posted_readers/`, `--ceo-override-posted --reason "..."` atomic WAL patching updating `CHAPTER_MAP.csv` (keeping `--ceo-republish-receipt` backward compatible), discrete `--chapters 102,107,144` selection, and `--publish-only` export (omitting redundant `FULL_Reader.txt`); added docs-only opt-in browser publishing guidance in `W5_CORRECTION_EXPORT.md` (`0` Playwright/browser runtime dependencies).
- **Custom Export `every_n_chapters` & Radar Parity:** Added strict allowlisted `split_mode: "every_n_chapters"` custom export template support (`string.Formatter` permitting only `{chapter}`/`{title}` placeholders); ported advisory radar checks (`longest_match`, `mixed_script`, `reverse_glossary_leak`, `double_bracket`, `duplicate_paragraph >= 60`, optional zh OCR noise) and `colloquial_shorthand=True` for prose CJK numeral checks (`三百五 -> 350`) while keeping chapter-header parsing strict (`False`).
- **Zero-Network Offline Update Reminder & Bilingual Quick Start PDFs:** Added workspace-locked 21-day offline update reminder in git-ignored `user_config/USER_PREFERENCES.json` (`0` network calls, checked only at `W1` start and after `W5`/`W6` close, never at `NEW` or `W2–W4`, reset via `prefs-set --mark-update-checked` after `upgrade`); bundled unmodified bilingual Quick Start Guides at `docs/QUICK_START_EN.pdf` and `docs/QUICK_START_VI.pdf` (intentionally excluded from `SYSTEM_VERSIONS.json` and wheel package data for seamless future updates).
- **Honest Verification Disclosures:** External GUI translator apps (`AiNiee`, `LinguaGacha`, `GalTransl`, `Generic CSV/MD`, `Custom`) are **`UNTESTED (file-contract verified only)`** (disk format & encoding contracts verified; live third-party GUI execution not run), and non-EN/VI target language presets remain **`E3_NATIVE_HUMAN_PENDING`** pending native-speaker proofing.

### Fixed & Hardened
- **Unified Adapter Semantic Verification & Fixes (`WP3`):** Consolidated `verify_projected_glossary_semantics` in `core/workflow/adapters/_base.py` across all 6 external adapters + `agent_direct`; fixed `ainiee.py` (`NEW-01`: only `source == target` entries enter `exclusion_list.json`, `negative_guards` routed to `info/TRANSLATOR_BRIEF.md`), `galtransl.py` (`NEW-02`: sanitize `\t\r\n` across both `GPT字典.txt` & `postDict.txt` with global-replace warning), and `_base.py#always_inject_cast_gender_block` (`R02-11`: prioritize batch-present characters rather than hard `[:80]` canonical-ID truncation).
- **Utilities, Adoption & Drift Guards (`WP4`):** Fixed `NEW-10` (safe `string.Formatter`, `/wiki` Markdown `|`/`\n` escaping, default `--up-to-chapter` to latest `POSTED` cutoff, `--edition` & `--omit-summaries`), `R04-04` (`diff-view` `MISSING` & preview labeling), `apply-reader` `UNSYNCED_MANUAL_EDIT` drift guard, `w4-blind-reader.md` reader-perspective guidance synced across all 5 ADE bridges, and `scan-adoption-inputs` explicitly distinguishing unpublished translated drafts from truly `POSTED` chapters.
- **Inherited BUILD 1 Hardening (`WP0–WP2`):** Unified cross-OS locks, `check_input_path` containment, strict UTF-8 file I/O, and schema/integrity parity.

## [1.1.1] - 2026-12-08

### Fixed
- **Prevented False `site-packages` Workspaces in Standalone Wheel Installs:** Removed `core/WORKSPACE.json` from `pyproject.toml` wheel package data and added explicit `site-packages` / `dist-packages` rejection across `untw.py` and `core/workflow/helpers/_common.py#resolve_workspace` (`SITE_PACKAGES_WORKSPACE_FORBIDDEN`, `exit 2`). Operational commands from an installed wheel now require `UNTW_ROOT` or `--workspace` (`--root` for `lint`/`bridges`) pointing to a real workspace, preventing accidental `novels/` or `user_config/` writes into `site-packages/` while keeping `--help`, `--version`, and subcommand `--help` working anywhere.
- **Fail-Closed `preset-list` Guard:** `batch.py preset-list` now raises `MISSING_PRESETS_DIR` / `EMPTY_PRESETS_DIR` (`exit 2`) instead of returning `status: "OK"` with empty preset arrays when `presets/` or any tracked preset folder is missing or empty.
- **CI Wheel Negative & Positive Matrix Verification:** Added explicit `.github/workflows/ci.yml` assertions ensuring `core/WORKSPACE.json` is omitted from built wheels, standalone `untw` fails closed (`exit 2`) without a workspace, and both `UNTW_ROOT` and `--workspace` succeed cleanly.

### Changed
- **Source-First GitHub Releases:** GitHub Releases (`v1.1.1+`) publish the complete workspace `source.zip` and `SHA256SUMS.txt` so users never mistake a Python CLI wheel or sdist for the full AI Editor Workspace; PEP 517 wheel/sdist build compatibility (`pyproject.toml`, local `pip install --no-deps .`, and 3-OS CI verification) remains intact for advanced users. Updated `README.md`, `START_HERE.md`, `UPGRADE.md`, and `CLI_INTERFACE.md` to document this clearly.

## [1.1.0] - 2026-12-08

### Added
- **Full 3D Multi-Language Preset Matrix (`4 × 16 × 7`):** Shipped `4` flagship source packs (`zh`, `ja`, `ko`, `en`), `16` target language packs (`en`, `vi`, `zh`, `ja`, `ko`, `es`, `id`, `pt`, `ru`, `th`, `fr`, `de`, `ar`, `tr`, `it`, `hi`), and `7` language-neutral genres (including `mythology_horror_supernatural`) as living baseline presets verified through automated schema, OS-timeout ReDoS, 8-script, consumer-path, and `Stage A` empirical language-probe checks (evolving continuously via real-world native usage and community feedback), with Cold-Shelf on-demand lookup and custom user preset scaffolding (`batch.py preset-list`, `preset-scaffold --scope user`).
- **Legacy Project Adoption & Controlled Preset Refresh:** Added `batch.py scan-adoption-inputs` and `guarded_patch.py commit-deltas --stage-context new-adoption` for onboarding in-progress external translations, plus `batch.py init-preset-snapshot` and rollback-safe `--stage-context preset-refresh` for future-only preset evolution.
- **8-Script Verification, Cross-Latin Discrimination & RTL EPUB 3:** Added Unicode `_script_profile`, Stage 2b sibling Latin target discrimination with `INCONCLUSIVE` short-text guard, per-chapter `NEGATIVE_KEEP` CJK allowlists in `validate-w3-chunk`, full LTR/RTL EPUB 3 validation in `export.py` and `diff-view`, and `HOLD` chapter filtering on `FULL_Reader` outputs after `POSTED` byte verification.
- **Clean-Front Gate Transparency & Guarded Operations:** Added `batch.py render-gate-report` separating readable human Markdown (`100%` finding IDs and full original/edited quotes) from machine verification manifests; added `batch.py unhold`, `switch-w3-lane`, paginated `glossary-query` cursors with drift protection, `check-source` duplicate-heading & multilingual VIP stub gates, `apply-reader` exact locus disambiguation & heading/lock guards, `radar.py sweep-family` multi-match alignment, and fail-closed `check_input_path` path containment separating internal workspace paths from user-authorized external inputs.
- **Lean Continuous W4 Independent QA & `1W / 1-Session` Hygiene:** Capped concurrent independent QA reviewers at `<= 2` with `1` continuous warm-cache reviewer as the default (5-factor workload trigger matrix, lossless `raw0_identical` context deduplication retaining `100%` of unchanged items, per-wave JSONL flush, and `2 -> 1` rate-limit fallback); captured optional workflow/assist preferences in `USER_PREFERENCES.json`; kept unattended cross-stage continuous chaining experimental (`v1.2.0` pending multi-language benchmark).
- **Hardened Tier-3 Core Evolution:** Added `harness_surfaces.json` protection tiers (`LOCKED`, `REVIEW_REQUIRED`, `MUTABLE`) with temp-workspace dry-run validation under `.system.lock`.

### Fixed
- Refined regexes in `radar.py` (sentence boundary vs dialogue attribution tags, custom `mid_sentence_prefix_regex: null` fallback, full heading+body CJK check) and updated `mid_sentence_prefix_regex` across `en`, `vi`, `es`, `fr`, `id`, `it`, `pt`, `ru`, and `tr` target presets; removed unmeasured prose percentage thresholds in favor of empirical checks; updated `check-a51` to evaluate latest effective finding state and detect cross-session pending conflicts while keeping `Fix-Loop Cap = 2` scoped strictly to non-progressing defect loops.

## [1.0.0] - 2026-12-07

### Added
- **Legal & Packaging Foundation (`AGPL-3.0-only`):** Full FSF `LICENSE`, unified FSF-aligned `Output Ownership` notice (`NOTICE`, `README.md`, `START_HERE.md`), `THIRD_PARTY_NOTICES.json` + `THIRD_PARTY_LICENSES.md`, PEP 517 `pyproject.toml` (`requires-python = ">=3.11,<3.16"`, `dependencies = []`), and root launcher `untw.py`.
- **Three Mandatory Security & Concurrency Contracts:**
  - `P0-1`: Code-enforced Cloud `Data-Egress Gate` (`integrity.py check-egress-consent` + per-novel `staging/egress_consent.json` SHA/scope check).
  - `P0-2`: Cross-OS stable locking (`_os_lock.py`: Windows `msvcrt` offset-0 / POSIX `fcntl.flock` + Win/Linux/macOS PID+start-time liveness) and WAL atomic recovery (`_common.py`).
  - `P0-3`: Explicit 7-file Tier-2 `W4` Gate-1 vs post-close `W6` boundary, `NO_PROMOTION`, `fast_publish_after_w4`, and Tier-3 global quiescence stopping `.py`/schema/Protected Evaluators at `QUEUED_FOR_HUMAN_REVIEW`.
- **Dual W3 Translation Lanes:** 6 built-in adapters (`tbl`, `ainiee`, `linguagacha`, `galtransl`, `generic_csv_md`, `agent_direct`) + pure declarative anti-RCE JSON `custom.py`, deterministic Always-Injected `# CAST - CHARACTER GENDERS <= 80`, and Lane B `w3-chunk-translator` (`w3-plan`, `w3-next --reclaim`, 6-layer `prev_scene_v2` bundles, `validate-w3-chunk`, `merge-w3-direct`).
- **Language-Neutral Multilang Engine:** 2-Stage `intake-raw0` Language Verifier (`MASTER_GLOSSARY` + `[...]` exemption, Kanji-in-`ja`), dynamic Unicode `density_factor` radar (`>20x`, `arinashi`, fullwidth punctuation/brackets/ellipsis/empty-parens/em-dash, 2-tier Latin capitalization, CJK `亿/億`/`万/萬` magnitude checks, `deprecated_targets[]` + `SOURCE_EXPLICIT_EXCEPTION`), dirty EPUB/DOCX/Ruby/LitRPG `convert-source` v2 with PUA hard-stop, and 2-phase `clean-source`.
- **QA, Export & Self-Evolution:** `full_mode` vs `light_mode` (`SPOT_CHECKED` honest receipt), sticky `CONTAMINATED`, `E_reverts_fix`, `/compare`, `/save-edits`, spoiler-free `/wiki`, validated stdlib EPUB 3 export + neutral Vietnamese custom split template, Controlled Self-Pruning (`KEEP|MERGE|REPLACE|RETIRE`), 11-column `ISSUES_AND_LESSONS.csv` + Union-Find `> 100` WAL rollover, and 3-layer **Interrupted-Dispatch Reconciliation (`RESUME FIRST — RE-DISPATCH LAST`)** across `AGENTS.md`, always-on safety invariants, 5-ADE bridges, `TASK_RESULT`/`BATCH_STATE` schemas, `batch.py resume`, and fail-closed `w3-next` session/output guards.
- **3D Presets & Multi-ADE Harness:** Complete `source_languages` (`zh`, `ja`, `ko`, `en`), `target_languages` (`vi`, `en`, `zh`), and `genres` (6 packs) seeded once at `NEW`, 8 stage docs, 6 root `.agents/skills/untw-*` + Clean-Host Fallback, 5-ADE generated wrappers (`.claude`, `.codex/*.toml`, `.opencode`, `.cursor`, `.github/agents`), `tools/lint_harness.py`, `tools/sync_agent_bridges.py`, Pure-XML Light/Dark Hero SVG, and 3-OS × Python `3.11–3.15` GitHub Actions CI.
