# Upgrading UNTW Safely (`upgrade`)

Ask your assistant to update UNTW.

> “Upgrade UNTW to 2.1.5, back up and remove only the superseded workflow files I haven’t edited.”

## From 1.5.13 to 2.0.0

Before replacing Core, read this transition in the verified new release. Start with the installed 1.5.13 launcher. Pin the product, version and source ZIP SHA-256 to one official release. A preview or version request stays read-only. For a requested update pause active writers and check outstanding WAL and recovery journals. A cleanly paused batch may remain open.

1. Run `python -B untw.py upgrade --zip "<ZIP>" --check-only --json`. Require exit 0, `status=OK`, `check_only=true` and the expected hash. Match `removed_files` against both manifests and the installed old hashes, including the unmodified guides merged into stages and roles. Do not infer safety from a missing conflicts field. Stop on `UPGRADE_LOCAL_CONFLICT` or any uncertain provenance. Never force an edited template.
2. The quoted request covers only unchanged superseded Core files. For a shorter request without this authority, ask once before retirement, including after `UPGRADE_RETIRE_CONFIRMATION`. “May I back up and remove the unmodified guides that were merged into this release?” Never combine `--latest` and `--allow-retire`. If the temporary ZIP expired, reacquire the same release, recheck SHA-256 and preview the pinned ZIP again.
3. With authority, use `python -B untw.py upgrade --zip "<ZIP>" --allow-retire --json` on that exact archive. The updater checks again under lock, backs up before swap and journals recovery. Do not delete folders by hand. Under `novels/` only `novels/_template/` changes. Preserve all user novels, private preferences, local customizations and the merged workspace marker.
4. Check the running version, manifest, `core_hydration_zip_refresh` and `saved_skill_changed`. When `post_check` is missing, run `python -B untw.py --version` and `python -B untw.py diagnose --json` once in the upgraded workspace. Keep warnings explicit. On Hybrid verify the PC cache and wait for Drive convergence. Check the current account’s saved Skill after any update. Do not run developer suites or load manuscripts to verify Core.

## Updates initiated from v2 (including v2.1.5)

For a requested update, `upgrade --latest` can retire a formerly managed file only when the verified release no longer contains it and its bytes match the previous manifest. Backups, lock, journal and conflict checks still apply. Leave untracked files alone. A manually supplied ZIP still needs explicit authority and the pinned path when retiring files (`--allow-retire`). Use `--check-only` for previews.

**Upgrading from v2.0.3 (legacy markers & retired config keys):** The v2.1.0 updater reads legacy markers containing retired `w3_lanes.external_adapter` fields and emits a clean marker on valid upgrade (never rewriting the marker during `diagnose`). `_post_check` runs uniformly after lock release for `--latest`, `--zip`, and real `NOOP` (never for previews or check-reminder). If an older v2.0.3 updater lacks `post_check`, run `python -B untw.py diagnose --json` once from the new launcher.

- **`lifecycle_status` (optional):** On `NOVEL_PROFILE.json`, set `active`, `completed`, or `archived` only when requested by the user. Missing keeps existing behavior. `completed`/`archived` suppresses periodic upgrade reminders while keeping read/export open.
- **Cleaning retired config keys (`--clean-config`):** Run `python -B untw.py batch migrate-novel --novel ID --clean-config --dry-run` (then `--apply` when authorized). Runs independently of Master v2 status, backs up first, diffs, and removes only retired keys (`default_w3_lane`, `default_w3_adapter`, `w3_lane`, `w3_adapter`, `no_ask_lane`) at the authorized profile/prefs scope — never touching history or global prefs when authorized for one book only.
- **Breaking change for helpers reading `slice-window` / `build-review-pkg` `out`:** By default these commands now emit `read_parts` (no full parallel JSON); `out` points to the first reading part. Pass `--debug-json` when a diagnostic script expects the full JSON path.


**PC · Installed v2 launcher**

```text
python -B untw.py upgrade --latest --json
```

The assistant handles these steps. Skip the separate reminder on upgrade turns. Use `upgrade --latest` for a requested upgrade or add `--check-only` for a preview. If the installed launcher predates this flag, use the verified release launcher and ZIP procedure below. On the first writable turn, `upgrade --check-reminder` checks at most once every seven days by default. Mention a newer version in one line at the end of the first reply. Never run this in read-only mode.

Use the returned `post_check` for both apply and NOOP. Only when absent, verify the version and run `diagnose --json` once in the target. No developer suites or manuscript inspection to verify Core. After a real Core upgrade succeeds, reopen the updated `UPGRADE.md` (`## After the upgrade`; on Drive B read it from the verified hydrated sandbox) before replying so current post-upgrade guidance applies. A same-tag refresh needs an explicit upgrade request because the weekly reminder compares version numbers.

**Cloud.** Pin one official release, including same-tag updates. Fetch its `-source.zip` asset and `CORE_HYDRATION.zip` with `SHA256SUMS.txt` (prefer `curl -fsSL --retry 3` on Linux). Verify both SHA-256 values, the source manifest and release identity before use. Stop on mixed builds. Use the official cache directly in a fresh empty sandbox directory. Never rebuild it in the sandbox or clear an old directory. Use the verified ZIP procedure there. Before replacing full-tree files, check Drive against the opening baseline, hashing uncertain files even at equal size. Keep the merged core/WORKSPACE.json. Write only changes, with the cache after Core and SYSTEM_VERSIONS.json last. Follow the archive and recovery rules in [the Skill](docs/GEMINI_TASK_USER_SKILL.md). After readback, require hydrate MATCH against the independent live manifest, restore the live marker, check version and diagnose. Report Drive, PC sync and each account's Skill separately.

On B hydrate the installed version in an isolated sandbox and use the verified pinned path there to merge the marker and retire old package members. Compare with a fresh hydrate of the official cache against its separate source manifest. Do not remove individual guides from Drive, pass retirement options to Drive or upload the sandbox. Under normal archive and ID safeguards replace only the launcher, merged marker, official cache and finally the manifest. Read all four back by ID, verify SHA-256 and require a clean hydrate MATCH. Preserve old IDs until verified. A full A workspace stays full, with PC authoritative on Hybrid.
At final IDs verify every changed file's unique name, parent, size and raw non-Docs type. Compare all available SHA-256 or MD5 metadata to local bytes in batches. If some checksums are present, read back individual missing checksums. If the host exposes none at all, avoid bulk downloads over 20 files. Always read back SHA-256 for all four critical files and every suspect file. Any mismatch stops completion. Hydrate the downloaded cache into an empty folder against the independent live manifest and require MATCH. Report reduced coverage when checksums are unavailable.
Compare saved_skill_sha256 to the previous template. If changed, update this account's saved Skill automatically when supported, preserving A/B and user choices. Verify by reading it back. Otherwise supply the exact replacement if needed. Leave an unchanged Skill alone.

## Official Release Source & Public Boundary

- **Official release channel:** [UNTW Public Releases](https://github.com/minseane/universal-novel-translation-workflow/releases/latest) (product `universal-novel-translation-workflow` in `pyproject.toml`). Never pull an arbitrary unverified `HEAD` commit as a release upgrade, and never hardcode a single release number as permanent.
- **How `upgrade` works:** The assistant identifies the installed product (`UNTW`), fetches the matching official release ZIP (or accepts a verified ZIP you supply if network access is unavailable, stating the exact obstacle), and checks archive root, product name, version, required files, SHA-256 integrity, and managed allowlist scope using the built-in release upgrade commands (`untw.py upgrade` / `integrity upgrade-zip` / `integrity upgrade-recover`)—never a separate standalone updater app.
- Local changes to books, custom presets and user preferences stay local. Apply shared code updates from a verified matching release while writers are paused.

## Protected User Data (NEVER Overwritten by Upgrades)

- `novels/<your_novel_id>/` (all sources, glossaries, style guides, batches, drafts, archived posted copies, and exports; git-ignored except `novels/_template/`)
- `user_config/` (`USER_PREFERENCES.json`, `LOCAL_RULES.md`, `registered_novels.json`, custom presets under `user_config/presets/`, custom JSON adapters; git-ignored except `user_config/.gitkeep`)

## Upstream Managed Allowlist

The ZIP updater manages the static distribution files below. It merges only the version in `core/WORKSPACE.json` and keeps local history and pending recovery data separate.

- `.gitignore`, `.gitattributes`, `AGENTS.md`, `CLAUDE.md`, `untw.py`, `harness_surfaces.json`, `pyproject.toml`, `LICENSE`, `NOTICE`, `THIRD_PARTY_NOTICES.json`, `THIRD_PARTY_LICENSES.md`, `README.md`, `START_HERE.md`, `UPGRADE.md`, `CONTRIBUTING.md`, `CHANGELOG.md`
- `.agents/`, `.claude/`, `.codex/`, `.opencode/`, `.cursor/`, `.github/`, `assets/`, `core/`, `docs/`, `presets/`, `tools/`, `novels/_template/`

`user_config/.gitkeep` and `_drive_superseded/previews/.gitkeep` are Git placeholders only. The updater and hydration cache exclude all of `user_config/` and `_drive_superseded/`.

Managed distribution files—including user guides such as `START_HERE.md`, `UPGRADE.md`, and `docs/GEMINI_TASK_USER_SKILL.md`—are compared against the release manifest (`SYSTEM_VERSIONS.json` / `RELEASE_MANIFEST.json`) so local customizations are detected and preserved instead of silently overwritten.

---

## Compatibility with Existing Books & Earlier Versions

- **Zero forced migration:** Existing books, glossaries, style guides, chapter maps, paused batches, older Reader copies, archived `history/posted_readers` references, and `QUICK_START_*.pdf` guides remain readable in place.
- **Paused batches vs. live writes:** An in-progress batch that is **cleanly paused** (no active writing process, no live helper locks, no half-written files, and zero unresolved WAL intents) does **not** need to be force-closed or artificially approved before upgrading. Resolve any pending WAL intent first (`python -B untw.py batch resume --novel <id>` to inspect read-only, then `python -B untw.py batch recover --novel <id> --intent <filename>` if needed). Never fake-approve work merely to clear an upgrade gate.
- **Streamlined runtime:** Legacy certification ledgers, session-slot checks, offline update reminders, and Tier-3 self-promotion commands are retired; older project history stays readable without re-running completed batches. For full version-by-version release notes, see [CHANGELOG.md](CHANGELOG.md).

---

## Path A — Git Checkout (developers only)

1. Save a verified copy of the entire installation, including untracked and ignored files. Review `git status --short`, `git diff`, and `git ls-files -- novels/ user_config/`. Keep private books, credentials, and personal settings outside the tracked distribution. Resolve any unfinished writes with the original version first.
2. Compare the chosen verified release tag or revision against your current copy. Keep the original checkout intact and test the new revision in a separate clean checkout. Contact a remote only with permission. Follow **B2** to verify copies of your own books and settings, and review local customizations individually. Never point two writers at the same book.
3. Verify the updated checkout before switching:
   ```text
   python -B untw.py --version
   python -B untw.py diagnose --json
   python -B tools/lint_harness.py --strict
   python -B tools/sync_agent_bridges.py --check
   python -B -W error::DeprecationWarning -m unittest discover -s core/workflow/tests -t . -v
   ```

## Path B — Pinned ZIP, offline or legacy launcher

### B1. Preview, Apply, and Recover an In-Place ZIP Upgrade

For Gemini Tasks, prefer PC and Drive sync for larger upgrades (roughly 15–20 files or more) when available. For multi-file Cloud swaps keep temporary ID notes in the sandbox and recheck Drive after compaction. Before reporting, revisit `core/workflow/COMMUNICATION_PROTOCOL.md` and distinguish temporary readback, final Drive verification and PC sync.

**From 1.5.2.** Run both commands from the verified new release extracted separately. Point `--workspace` at the old installation. Add `--base-dir "<PRIOR_CLEAN>"` to **both** commands using an untouched copy of the same 1.5.2 distribution, because that version lacked hashes for some files. Without a clean matching base, use B2. Run the final checks inside the upgraded folder.

Preserve verified backups. Pause writers and check WAL. Verify the official release ZIP against trusted release metadata before applying.

1. **Preview managed changes (read-only):**
   ```text
   python -B untw.py upgrade --workspace "<TARGET>" --zip "<ZIP>" --check-only --json
   ```
   Apply only within the authority for that archive, including any retirements. Resolve local conflicts first.
   - If a managed file was edited or removed locally, UNTW stops the transaction and reports the conflict.
   - For other older installations missing prior hashes, pass `--base-dir "<PRIOR_CLEAN>"` when a matching prior release copy is available—keeping permanent `CLEAN`/`OLD` folders or downloading two ZIPs is **not** required by default. If provenance remains unclear, keep your local customization and inspect the un-updated file manually.
   - If essential Core files are missing or damaged, do not perform a partial install—use **B2** to extract a clean sibling folder beside the existing workspace.
2. **Apply the verified release in the same turn if clean.**
   ```text
   python -B untw.py integrity --workspace "<TARGET>" --json upgrade-zip --zip "<ZIP>"
   ```
   *(Or run `python -B untw.py upgrade --workspace "<TARGET>" --zip "<ZIP>" --json` where routed by the launcher. Include `--allow-retire` only when you explicitly approve removing the listed obsolete distribution files that have no local edits. Every replaced or retired file is backed up before swap; `novels/<your_novel_id>/` and `user_config/` are never copied or overwritten.)*
3. **Refresh hydration cache (PC only):**
   Check the automatic refresh result first. Only if missing or stale after a successful Core upgrade, refresh `_gemini_tasks/CORE_HYDRATION.zip` from the verified updated distribution using the built-in tool. If cache refresh fails, keep the committed Core upgrade intact, note that the cache is stale, and work from the verified clean workspace until the cache is rebuilt. Never split a separate release archive just to exclude tests.
4. **Recover an interrupted upgrade:**
   If a power loss or crash interrupts the swap mid-flight, keep both copies and the pending upgrade journal, then run recovery from a verified launcher:
   ```text
   python -B untw.py integrity --workspace "<TARGET>" --json upgrade-recover --patch-id "<ID>"
   ```
   *(Pass the pending upgrade/journal ID if prompted by `diagnose --json`.)* Stop on any unexpected file state. Once recovery completes or the journal closes, rolling back further requires your verified pre-upgrade backup compared carefully against any later edits.
5. **Verify the installed version and health.**
   If post_check is absent, run `python -B untw.py --version` and `python -B untw.py diagnose --json` once from the installed target. Always verify Cloud hydration.

### B2. Clean Sibling-Folder Fallback (Class 0 Bootstrap)

1. If Python cannot launch `untw.py` (or essential Core files are missing), extract the verified official release ZIP into a fresh sibling folder (for example, `UNTW_vNext/`).
2. Copy **only** your protected `novels/<your_novel_id>/` directories and `user_config/` files into the fresh folder.
3. Check the new folder with the runtime checks above before switching. Keep the backup.

## Keeping Settings for Existing Books

Existing seeded novels keep their frozen `NOVEL_PROFILE.json#effective_config` across upgrades (zero live-link). New preset improvements apply automatically to future `NEW` projects without silently altering ongoing books.

Preserve historical snapshots and existing book choices. If you want to adopt a newer convention from an updated preset, compare its effect on a real passage and an exception first, then apply only the selected project change with its explicit scope. Keep older releases and active chapter text intact.

## After the upgrade

After Core, cache and Skill checks for this environment (and after reopening the updated `UPGRADE.md` on a real Core upgrade; on Drive B read it from the hydrated verified sandbox), check `legacy_novels` from `post_check` or `diagnose` AND check whether an active **Latest-Release Project Delta** applies below. On Drive B inspect only the relevant authorized Drive novel folders by ID/parent for display names and raw Master version when needed; an empty hydration folder says nothing about books, and missing CAST alone never identifies v1.

- **Single combined question for undecided books (never two separate prompts):** Only after a real Core upgrade — skip on NOOP, preview, check-reminder, minor W5 edits, re-export, or when only `completed`/`archived` `v1` books remain (`completed` `v2` books may still be refreshed if chosen). Inventory lightly from existing metadata/files (`BATCH_STATE.json` → `stage`) without deep-scanning sources or manually reloading every `MASTER_GLOSSARY.json` after machine checks. Distinguish: (a) confirmed `v1` books, (b) eligible `v2` books between batches or completed, and (c) books with any open `W2–W5` batch (even cleanly paused) or unclear status (report as deferred; never auto-close batches). Ask **once in plain language** for undecided choices, e.g.:
  > “Book A still uses the older storage format, which I can back up and migrate. Book B is eligible for a foundation profile refresh with independent pre-write review. Book C has an open batch so I will leave it untouched. Would you like me to handle A, B, both, or leave them for later?”
  Drop inapplicable clauses; if no book is eligible right now, report only what is deferred. Silence or deferral ends the update with all novels untouched. Keep Drive write consent separate (do not re-ask if already clearly granted).
- **Explicit user requests & multi-generation jumps:** If the user already named the target books/scope (or explicitly requests a `v1` migration or older `v2` profile refresh across multiple versions), execute **Part 2** directly within that exact scope without re-asking.

### Part 1 — Latest-Release Project Delta (`v2.1.2 → v2.1.3–2.1.5`)

*(Maintainer rule: keep this short section ONLY when the newest release vs. the immediately preceding latest release meaningfully impacts or recommends refreshing existing novel projects. Delete this block cleanly on the next Core-only release; always keep Part 2 below permanently.)*

- **Who this applies to (evidence-based, never guess age):** Do not equate the installed Core version with when a book's profile was created or refreshed (schemas have no refresh timestamp). Identify older `v2` candidates from observable evidence only: seed metadata, missing or invalid required genre metadata, thin or oversized `CANON_STYLE.md` (`> 8 KiB` reminds dedup; `> 10 KiB` mixed legacy files are skipped when `NEW` cross-references style), or stale progress/source notes. If evidence is unclear, do not claim the book predates `v2.1.3` and do not write. Exclude books already created or refreshed on `v2.1.3+`, and defer any book with an unclosed `W2–W5` batch or unclear status.
- Include eligible books in the single combined post-upgrade question above; once approved, run **Part 2B** without asking piecemeal per novel.

---

### Part 2 — Permanent General Guide for Existing Novels (Multi-Generation Upgrades)

#### A. `v1 → v2` Structure Migration (`legacy_novels`)

When undecided `v1` books remain after a Core upgrade (included in the single combined question above; e.g. the `v1` clause: *“Would you like me to back up, organize and independently check either of your older novels, North Wind and The Crossing, now or wait until you resume translation?”*), or before resuming `W1–W4` on an undecided `v1` book (skip `completed`/`archived` `v1` reminders; use `v1` snapshots directly for minor W5 edits or re-exports):

- **Review by write scope:** Core-only upgrades, mechanical `--clean-config` cleanup (a separate authorized command — never a Master migration; backup + diff), checks and no-ops with zero interpretive changes require technical checks only. Stop on unexpected private writes. For any authorized `v1 → v2` knowledge-structure migration with interpretive changes, back up first, then require read-only `core/workflow/subagents/independent-qa-reviewer.md` (mid-tier High, `Upgrade` section) on actual results after `REVIEW` before handoff (do not apply two-pass `NEW` review to mechanical conversions). Keep the backup until QA and user confirmation. Novel migration never grants configuration access.
- **One selected `v1` novel at a time:** Check edition, raw schema version, source hashes and unfinished packets. Finish or reconcile pending work first. Preserve historical W2 evidence including empty versus missing lists. Reconcile effective decisions with their contemporary choices, later authorized revisions, locks, actual occurrences and exceptions. Keep homonyms separate and check existing senses before merging. Never append obsolete instructions or promote an old single-chapter choice to a global rule.
  1. Run `python -B untw.py batch migrate-novel --novel ID --dry-run`. If using `--patch-file FILE`, follow the full-replacement `NO-LOSS` contract in [CLI_INTERFACE.md](core/workflow/helpers/CLI_INTERFACE.md): omit unchanged keys, compare full old vs. proposed text when supplying `canon_style`, `domain_errors` or `profile_notes` (which replace the whole file/field), preserve exceptions, and check interpretive profile proposals before writing. Separate individual voice, directed relationships, scoped B/C usage, narrative rules and lore; verify unresolved items against source evidence.
  2. Preview with the exact `--patch-file FILE` and require 0 issues before applying `python -B untw.py batch migrate-novel --novel ID --apply` with that same file. Keep the single verified pre-write backup, including previous history. The guarded write returns `REVIEW`. Check the actual diff and report the pending independent review. Do not touch other novels, sources, RAW0, prior Readers, posted files or closed batches.
  3. Before handoff request one [independent reviewer](core/workflow/subagents/independent-qa-reviewer.md) (mid-tier High, `Upgrade` section) for the backup, exception, and real-packet comparison, with additional equal peers by load. Supply the original backup, actual results and relevant slices. Inspect `diagnose --novel ID --json`. For open work only, use a valid `w3-next --check-only` preview or appropriate `slice-window` in fresh staging (W4 requires an actual draft). Check actual projection and first issued Direct input separately. Never issue mock work or reopen a closed batch for proof. Resolve defects and report any open check clearly while preserving the backup.

#### B. Older `v2` Foundation Profile Refresh (`NO-LOSS`, One Novel at a Time)

Use this workflow when refreshing older `v2` novel foundations (`NOVEL_PROFILE.json`, `CANON_STYLE.md`, `DOMAIN_ERRORS_AND_LORE.md`) after multi-generation upgrades or an approved Latest-Release Delta. Prioritize active books between batches first, then completed books.

1. **Strict isolation, read/write scope & open batches:** Never open `user_config/`, Hako config, or any other novel's files (cross-novel craft consultation is restricted exclusively to Main in `NEW` under `NEW.md` — never in Upgrade). Read only the necessary evidence of the selected book, keeping `SOURCE/ORIGINAL/`, `SOURCE/CORRECTED/`, `WITNESSES/`, `RAW0.txt`, `Reader_CURRENT.txt`, `CHAPTER_MAP.csv`, history and `publish/hako_ledger.json` strictly **read-only**. Write ONLY `NOVEL_PROFILE.json`, `CANON_STYLE.md` and `DOMAIN_ERRORS_AND_LORE.md` of approved novels — **discovering a defect outside these 3 files never grants write permission** (only report its exact location). Defer any novel with an unclosed `W2–W5` batch (even cleanly paused) or unclear status without closing the batch; continue other eligible books. Route ongoing `v1` novels to Part 2A (keep completed `v1` books on `v1` without creating `CAST_RELATIONS.json`). Stop writes and report if a `v2` novel is missing `CAST_RELATIONS.json`.
2. **Real progress, source & deep reading (no skimming):** Distinguish translated (`Reader_CURRENT.txt`) vs. posted (`POSTED`) milestones; record unknown status plainly. Follow the exact edition, working source path (`ORIGINAL` vs. `CORRECTED`), encoding and EOL. A file absent from a sandbox or blocked by permissions is not proof of deletion — keep unverified parts intact and ask for the file if needed. Read the bundled pair and relevant genre guides (`presets/source_languages/<code>/qa_guide.md`, `presets/target_languages/<code>/style_guide.md`, `presets/genres/*.md`) and all 3 current foundation files completely (if `batch.py` resolves a custom guide under `user_config/`, neither Main nor QA opens `user_config/` guides via Part 2B — use the bundled `presets/` guides for method reference while preserving `effective_config.preset_snapshot_sha256`). Run `probe-source` when source is available (note: UNTW schemas require `primary_genre` and `effective_config`, so `probe-source --novel ID` stops if `primary_genre` is missing — never drop `--novel` blindly to default `zh/en/generic_prose`; if enough evidence exists, validate on an isolated schema-valid proposed copy keeping frozen `effective_config`; if evidence is missing, report the gap and defer that book) and read real scenes with `read_file`:
   - For active books: one small recent translated sample for continuity (plus opening scene if old Canon is sparse), and deep reads on the untranslated range (next chapter, 1–2 arc/register shifts, final chapter if present), plus targeted script scans on the untranslated range.
   - For completed books: inspect real available scenes as needed and skip looking for untranslated chapters.
   - If a rule is unclear, compare a scene where it applies with one where it might fail in this book. If evidence is missing, keep the existing choice and say what remains unverified. Report clearly which range scripts scanned, which scenes were deep-read, and any missing source or `DOMAIN_ERRORS_AND_LORE.md` as unverified — never claim word-by-word full-book reading or 100% OCR detection.
3. **Update only the 3 foundation files with strict `NO-LOSS`:**
   - **`NOVEL_PROFILE.json`:** Ensure valid `primary_genre` (and up to 2 non-duplicate `secondary_mixins` only when justified by evidence or user confirmation — never guess). Preserve historical notes when updating progress/working source path in `notes`. Set `lifecycle_status` **only when explicitly requested by the user** (never infer permission from seeing a book ended). **Never add `legacy_source_inventory_ref` (even `null`)** — UNTW profile schemas forbid unknown keys (`additionalProperties: false`). Never alter frozen `effective_config` (including `effective_config.preset_snapshot_sha256` — never add a top-level hash or re-seed), `schema_version`, `editions`, matching regexes or historical flags.
   - **`CANON_STYLE.md` & `DOMAIN_ERRORS_AND_LORE.md`:** Make rules clear, unambiguous and free of Core/guide duplication. Impose **no minimum byte floor** and **no fixed example count** (`> 8 KiB` is a dedup reminder only). Never delete a rule merely because a term appears in `MASTER_GLOSSARY.json` — preserve conditions, counterexamples, milestones, voice nuances and pointers when moving arc/chapter specifics into `DOMAIN_ERRORS_AND_LORE.md`. Fix stale operational notes contradicted by current Core, but never copy general CLI or optional publishing manuals into novel profiles.
   - **Out-of-scope `MASTER_GLOSSARY.json`:** Part 2B does NOT clean `MASTER_GLOSSARY.json` by default and never treats English or historical notes as junk (`terms.py` filters only pure admin/migration fragments in reading views, not all remarks). Only report suspected system junk leaking into `usage_note`; modify `MASTER_GLOSSARY.json` only under an explicit separate user request via standard `patch term --check-only` (checking `uses[]`, preserving locks, pending/conditional remarks, and non-empty meaningful `usage_note` ≥ 1 char on all `B`/`C` entries).
4. **Pre-write independent review (per novel, before overwriting):** Isolate packets per novel (never mix multiple books). Prepare the proposed files and diff against the untouched original (or recoverable backup) **before overwriting**. Keep roles strictly distinct (no third pass):
   - **Two-tier path (when both tiers and enough calls are available):** First run **1 read-only `mid-tier High` blind read** (`NEW / W1` blind-read task ONLY — never hand the full `Upgrade` card; receives `AGENTS.md` + proposed 3 files + compact Master/CAST or changed slice for large tables; no shell/source/guides; marks external targets `unverified`) → Main verifies external targets and fixes confirmed errors on the proposal → **1 fresh `flagship` primary QA** (`inherit` only when Main is also `flagship`; applies `NEW / W1` primary QA + `Upgrade` `NO-LOSS` criteria on the revised proposal; receives bundled `presets/` craft guides, diff vs. original, milestones/locks and live source paths; opens independent source scenes before reading Canon to check `NO-LOSS`, real scenes, cross-file consistency, zero bloat and scope).
   - **One-tier / one-call collapse:** Combine both tasks into **1 single independent review pass** per the `NEW` card and `Upgrade` `NO-LOSS` criteria (never run two same-tier passes).
   - **Missing independence, unresolved disagreement, or primary QA `NEEDS_FIX`:** Keep changes unwritten as a draft when independence is missing or material findings remain unresolved. If primary QA returns `NEEDS_FIX`, correct and verify the draft, summarize the material changes and obtain one confirmation for the corrected drafts before writing (do not add a third pass; never self-approve; do not re-ask for blind-read fixes resolved before primary QA; do not treat content confirmation as Drive write consent). Clean proposals cleared by primary QA under an approved request write directly.
5. **Safe write, readback & scoped `diagnose`:** Confirm the originals did not change concurrently and that the files to write match the exact version cleared by QA or explicitly approved by the user after correction, write only the approved files, read back edited sections, then run **`python -B untw.py diagnose --novel ID --json`** (always pass `--novel ID` per book so unrelated books' Master files are not reloaded). Treat `diagnose` as structural verification only — never proof of translation or craft quality. Fix only structural errors introduced by your approved diff within scope, report size warnings or out-of-scope issues without touching them, and summarize per book what changed, what stayed untouched, what remains unverified/deferred, and how many review passes actually ran.

#### C. Recovery & Rollback

Use `integrity upgrade-recover` only for a pending Core swap and `batch recover` for a verified pending novel intent under existing authority. To undo a completed update before migration, restore a matched Core, marker, cache and Skill. After a novel moved to v2, first reconcile subsequent edits against the verified backup and test coordinated restoration on a copy. Never open v2 data with v1 or overwrite later work.
