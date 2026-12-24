# Upgrading UNTW Safely (`upgrade`)

Ask your assistant to update UNTW.

> Upgrade UNTW to the latest official release.

**PC · Run once in the installed workspace**

```text
python -B untw.py upgrade --latest --json
```

The assistant handles these steps. Skip the separate reminder on upgrade turns. Use `upgrade --latest` for a requested upgrade or add `--check-only` for a preview. If the installed launcher predates this flag, use the verified release launcher and ZIP procedure below. On the first writable turn, `upgrade --check-reminder` checks at most once every seven days by default. Mention a newer version in one line at the end of the first reply. Never run this in read-only mode.

Use the returned `post_check` for both apply and NOOP. Only when absent, verify the version and run `diagnose --json` once in the target. No developer suites or manuscript inspection during a user update. A same-tag refresh needs an explicit upgrade request because the weekly reminder compares version numbers.

**Cloud.** Pin one official release, including same-tag updates. Fetch its `-source.zip` asset and `CORE_HYDRATION.zip` with `SHA256SUMS.txt` (prefer `curl -fsSL --retry 3` on Linux). Verify both SHA-256 values, the source manifest and release identity before use. Stop on mixed builds. Use the official cache directly in a fresh empty sandbox directory. Never rebuild it in the sandbox or clear an old directory. Use the verified ZIP procedure there. Before replacing full-tree files, check Drive against the opening baseline, hashing uncertain files even at equal size. Keep the merged core/WORKSPACE.json. Write only changes, with the cache after Core and SYSTEM_VERSIONS.json last. Follow the archive and recovery rules in [the Skill](docs/GEMINI_TASK_USER_SKILL.md). After readback, require hydrate MATCH against the independent live manifest, restore the live marker, check version and diagnose. Report Drive, PC sync and each account's Skill separately.

Use upgrade --latest with verified release metadata and SHA-256. For an explicit upgrade, preflight and apply in one turn if clean (no active write, pending WAL, local conflict or removal). A preview request stays read-only. Stop on ambiguity, preserve backups and book data. Use post_check from the installed launcher. If absent after apply or NOOP, run diagnose --json once at the target and verify its version. Report warnings or incomplete checks separately from the Core result. Always verify hydrate on Cloud. No developer suites or book inspection.
Hybrid uses the PC as authority, then waits for sync. In an established four-file Cloud workspace, replace only the launcher, workspace marker, Core cache and system manifest (last). Never reduce a full installation to four files. In a full Cloud installation, batch managed changes with the same ID, archive and rollback safeguards as normal saves. Keep old IDs until verified. Do not upload a sandbox workspace.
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

`user_config/.gitkeep` is a Git placeholder only. The updater and hydration cache exclude all of `user_config/`.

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

Keep a verified backup of the installation and its books. Stop all writers and resolve any pending WAL intents first—never mark unfinished work approved just to upgrade. Verify the official release ZIP (`ZIP`) against the publisher’s trusted release metadata before running.

1. **Preview managed changes (read-only):**
   ```text
   python -B untw.py upgrade --workspace "<TARGET>" --zip "<ZIP>" --check-only --json
   ```
   Resolve conflicts before applying. A clean preview needs no second approval for a requested upgrade.
   - If a managed file was edited or removed locally, UNTW stops the transaction and reports the conflict.
   - For other older installations missing prior hashes, pass `--base-dir "<PRIOR_CLEAN>"` when a matching prior release copy is available—keeping permanent `CLEAN`/`OLD` folders or downloading two ZIPs is **not** required by default. If provenance remains unclear, keep your local customization and inspect the un-updated file manually.
   - If essential Core files are missing or damaged, do not perform a partial install—use **B2** to extract a clean sibling folder beside the existing workspace.
2. **Apply the verified release in the same turn if clean.**
   ```text
   python -B untw.py integrity --workspace "<TARGET>" upgrade-zip --zip "<ZIP>" --json
   ```
   *(Or run `python -B untw.py upgrade --workspace "<TARGET>" --zip "<ZIP>" --json` where routed by the launcher. Include `--allow-retire` only when you explicitly approve removing the listed obsolete distribution files that have no local edits. Every replaced or retired file is backed up before swap; `novels/<your_novel_id>/` and `user_config/` are never copied or overwritten.)*
3. **Refresh hydration cache (PC only):**
   Check the automatic refresh result first. Only if missing or stale after a successful Core upgrade, refresh `_gemini_tasks/CORE_HYDRATION.zip` from the verified updated distribution using the built-in tool. If cache refresh fails, keep the committed Core upgrade intact, note that the cache is stale, and work from the verified clean workspace until the cache is rebuilt. Never split a separate release archive just to exclude tests.
4. **Recover an interrupted upgrade:**
   If a power loss or crash interrupts the swap mid-flight, keep both copies and the pending upgrade journal, then run recovery from a verified launcher:
   ```text
   python -B untw.py integrity --workspace "<TARGET>" upgrade-recover --json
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
