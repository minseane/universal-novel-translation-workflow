# Start Here — UNTW Operator Guide

> 📘 **Quick Start Guide (PDF):** [English (`docs/QUICK_START_EN.pdf`)](docs/QUICK_START_EN.pdf) · [Tiếng Việt (`docs/QUICK_START_VI.pdf`)](docs/QUICK_START_VI.pdf) — read directly or download and drop into your AI editor chat for a fast visual walkthrough.

Welcome to **Universal Novel Translation Workflow (`UNTW`)**. You never need to memorize CLI flags — talk to your AI assistant in your own language and let UNTW's zero-dependency Python helpers guard your files behind the scenes.

---

## 1. Quick Verification (30 Seconds)

Need the visual overview first? Open the Quick Start PDF ([English](docs/QUICK_START_EN.pdf) · [Tiếng Việt](docs/QUICK_START_VI.pdf)). Make sure Python `3.11–3.15` is installed, then run:

```bash
python -B untw.py --help
python -B untw.py diagnose --json
python -B tools/lint_harness.py --strict
python -B tools/sync_agent_bridges.py --check
```

All four commands require **zero pip packages** and work identically on Windows, macOS, and Linux. Always run from a full UNTW workspace (`git clone` or extracted Release `source.zip`); if you optionally install the Python package locally (`pip install --no-deps .`), pass `UNTW_ROOT=<workspace>` or `--workspace <workspace>`.

> **If something goes wrong at any stage (`/new` -> `W6`):** Run `python -B untw.py diagnose --json` first (100% read-only — zero file writes or locks). If Python itself (`3.11–3.15`) is missing or `untw.py` cannot start (Class 0 bootstrap issue), check `python --version`, confirm you are inside the UNTW folder containing `core/WORKSPACE.json`, and follow [UPGRADE.md](UPGRADE.md) or [core/workflow/COMMUNICATION_PROTOCOL.md](core/workflow/COMMUNICATION_PROTOCOL.md) — your `novels/` and `user_config/` folders stay untouched.

---

## 2. Starting a Novel (`/new`)

### Minimal Input Example
Type `/new` in chat. Your assistant asks for just 4 fields:
1. Novel title / short ID (e.g. `starlight_chronicle`)
2. Source & target languages (e.g. `ja -> en`, `zh -> vi`, `ko -> en`, `en -> vi`)
3. Primary genre (plus up to 2 optional secondary mixins)
4. Path to your source file (`.txt`, `.md`, `.epub`, or `.docx`)

### Rich Input Example
You can also paste everything in one message — including an existing glossary, preferred pronoun pairs, or a second witness edition:
> `/new "Chronicles of Dawn" (zh -> vi, fantasy_xianxia_xuanhuan + scifi_mystery_thriller), source at ./novels/dawn/SOURCE/ORIGINAL/raw.txt, Lane A TBL, EPUB + Markdown export.`

### Two-Stop Onboarding Rhythm
- **Stop 1:** Reviews encoding/EOL/PUA probe results (or existing files during **Project Adoption**, explicitly distinguishing unpublished translated drafts from truly `POSTED` chapters rather than locking all old translations automatically), selects from `4` source + `16` target + `7` genre 3D presets (or custom presets in `user_config/presets/`), chooses W3 lane (`Lane A` external tool vs `Lane B` `agent_direct`), QA mode (`full_mode` vs `light_mode`), export format (including `every_n_chapters` custom splits), and confirms your novel stays **Local-First by default** (`Data-Egress Gate`).
- **Stop 2:** Confirms the generated `novels/<id>/` folder (1-time frozen preset seed + preset snapshot for safe future `/upgrade` refreshes, `MASTER_GLOSSARY.json` clean or populated via `new-adoption`), gives plain-language external tool tips, and hands off to `/clean-source` or `/w1`.

---

## 3. Choosing Your W3 Translation Lane

| Lane | Best For | Supported Formats |
|---|---|---|
| **Lane A (`external_adapter`)** | Large books (`500–5,000+` chapters) using dedicated translators + API keys | `tbl` (3-file bundle), `ainiee` (4 JSON tables), `linguagacha` (flat JSON + `text_preserve`), `galtransl` (TSV `GPT字典.txt`), `generic_csv_md`, or pure declarative JSON `custom` (`user_config/adapters/*.json`) |
| **Lane B (`agent_direct`)** | Pilots, short/medium batches, or ADE subscriptions without external apps | Built-in `w3-chunk-translator` supporting `sequential`, `parallel_frozen`, and `continuous_work_order` (`w3-record` / `--shared-global` / `validate-w3-chunk --check-only`), `prev_scene_v2` bundles, `w3-next --reclaim` resume, and mandatory fresh-context `W4` review (`build-review-pkg`) |

Switch lanes anytime per batch by saying *"Run this batch with Lane B direct translation"* or *"Switch this batch to AiNiee"*.

---

## 4. On-Demand Utilities (`0` Overhead Until Called)

1. **Lock Your Manual Edits — `/save-edits`** *(or "Save the edits I just made to Reader_CURRENT.txt")*
   - Runs `python -B untw.py patch sync-manual-edit --novel <novel_id> --batch <batch_id>`.
   - Protects every manually edited sentence with **`E_reverts_fix`** (`actor: "user_manual_edit"`) so AI reviewers never overwrite your phrasing, while blocking accidental edits to `POSTED` chapters.
   - At the start of `/w5`, if UNTW detects unsynced disk changes, it asks one quick question before exporting.
2. **Two-Scope Surgical Errata for `POSTED` Chapters, Intentional `bulk-replace` & Hybrid / Mobile-Only**
   - **Scope 1 (in-scope / authorized chapters):** Automatically backs up the pre-edit snapshot under `history/posted_readers/`, applies atomic WAL patches (`apply-reader`, `sync-manual-edit`, or Python `bulk-replace`) with `--ceo-override --reason "..."` (or `--ceo-override-posted --reason "..."`), and supports discrete `--chapters 102,107,144` plus `--publish-only` scoped export (no duplicate `FULL_Reader.txt`).
   - **Scope 2 (older published chapters outside the current batch):** Always scans read-only first (`python -B untw.py radar sweep-posted --novel <id> --term "..."`) and asks explicit user confirmation before expanding edits.
   - **Mobile-Only / Hybrid, Complete System Bootstrap & Antigravity Remote Control:** Run zero-PC on phone + Google Drive + Gemini Tasks (**Variant B** in [docs/GEMINI_TASK_USER_SKILL.md](docs/GEMINI_TASK_USER_SKILL.md)), sync your existing PC folder via Drive Desktop (**Variant A: PC Hybrid**; optional sharing: share the same folder with Editor access and create the Skill on each additional Google account), or control your running Antigravity PC remotely in 3 steps (Settings -> Remote Control -> `https://antigravity.google.com` -> Remote tab). In Gemini Tasks (both PC Hybrid & Mobile-Only, Main & subagents), AI **hydrates the entire canonical lightweight working system** at session start (bounded parallel downloads, 0-byte file materialization when Drive size is 0, exact relative paths, verified `diagnose OK`) plus the active novel's complete lightweight authority files, then fetches heavy `novels/` source/history data selectively (`PINNED_PRIMARY` uses pinned canonical corrected source without eager `ORIGINAL`/`WITNESSES`, reuses valid sandbox files in-session, and excludes other novels, `.git/`, caches, `_drive_superseded/`, `_gemini_tasks/`, and unrelated history/exports; Gemini Tasks builds and reuses `_gemini_tasks/CORE_HYDRATION.zip` with 2-point live `SYSTEM_VERSIONS.json` checks against mixed-generation drift). *Runtime note:* Gemini Tasks sandbox may enforce `POLICY_DECISION_DENY` on direct Hako network calls (do not bypass; run Hako crawl/publish on PC or use `publish_bundle.json` Cloud -> PC handoff). Upgrade in place anytime with `python -B untw.py upgrade --zip <release.zip>`.

---

<a id="hako"></a>

### Optional Hako publishing

> “Preview chapters 21–24 for volume 2. Keep the note in chapter 22 at the same phrase. Wait before posting.”

Name the novel and the change. The assistant prepares the files, checks the volume and chapter IDs and shows the proposed changes. Keep chapters that require rich formatting or anchored notes out of a plain-text batch.

| Goal | What the assistant does |
| --- | --- |
| Retrieve authorized text | Preview the table of contents, select volumes, a range or individual chapters, resume or update a saved download, and rebuild TXT, Markdown or EPUB 3 offline. |
| Preserve notes | Place `[[note: explanation]]` after the phrase. Keep notes inline, collect endnotes or omit notes from the export on request. EPUB 3 supports linked footnotes. |
| Publish and revise | Create one chapter or upload a batch of 1–20 plain-text chapters up to 5 MB. Update existing chapters by ID, move or reorder chapters, and create, edit, reposition or remove notes. |
| Manage volumes and deletions | Create, rename and reorder volumes. Delete only empty volumes. Send one deletion request per chapter ID and distinguish a pending moderator request from a confirmed deletion. Never remove comments automatically. |

**Mobile-Only** users can prepare exports and post manually in a browser. With **Hybrid**, hand the bundle to the PC and verify its SHA-256 before use. **On PC**, authenticated actions require Playwright and a local browser profile outside synced folders. Keep passwords and cookies out of chat.

Review the target and changes before submission. If the outcome is unclear, the assistant stops to reconcile it without retrying. Exporting a file leaves publication status unchanged.

<details>
<summary>Preview commands for operators</summary>

Check `publish --help` first. If `manage` is unavailable, stop after export. For novel `N` and a fresh run ID `RUN`, the assistant prepares `novels/<novel_id>/staging/RUN/request.json` and runs `python -B untw.py publish manage --novel N --packet RUN` to produce `prepared.json`. Add `--apply` only with consent covering the exact data and operation. For updates to multiple mapped IDs, use a separate `update.json` packet with `publish sync --novel N --batch B --packet RUN`.

</details>

---

## 5. Operator Preferences, Offline Update Reminder & Optional Tools

- **Operator Preferences & Offline Update Reminder:** Communication stays clear, human-first, and complete by default (no `/level` tiering). Preferences (`language_proficiency`, `session_habit`, default lane/QA, `tool_decisions`) live in git-ignored `user_config/USER_PREFERENCES.json` and never weaken safety invariants. UNTW also includes a 100% offline (zero network calls) 21-day update reminder checked only between batches (start of `/w1` or after closing `/w5`/`/w6`, never during `/new` or `/w2–/w4`), which resets automatically after `/upgrade` and can be disabled anytime (`prefs-set --update-reminder off`).
- **Rare-Case Cold-Shelf:** For unusual source/formatting situations (mixed-language quotes, stat tables, split scenes, verse, non-standard numbering), your assistant consults [presets/RARE_CASE_INDEX.md](presets/RARE_CASE_INDEX.md) on demand without cluttering normal batches.
- **PDF & Rich Format Inputs:** UNTW's stdlib core handles `.txt`, `.md`, `.epub`, and `.docx` natively (`batch.py convert-source --preview-scope`). For `.pdf` manuscripts, install an optional external `markitdown-mcp` server in your ADE to convert PDF -> Markdown before `/new`.
- **Large Lore / Wiki Query (Optional `nlm` CLI behind `Data-Egress Gate`):** Private novels stay **Local-First by default**. UNTW never auto-runs `nlm login` or uploads files silently. To opt in for a specific novel, create and approve `novels/<id>/staging/egress_consent.json` verified by `python -B untw.py integrity check-egress-consent --novel <id> --service <service_name> --files <relpath>`.
- **Clean-Front Independent Review (`W4` & `W6`):** Gate reports (`batch.py render-gate-report`) keep human-readable Markdown clean (`100%` of finding IDs and full original/revised wording preserved; technical verification manifests stored separately in JSON). Independent QA uses **1 focused, independent reviewer** (`ON` by default in `full_mode`, optional `OFF` toggle for fast runs, forced `OFF` in `light_mode`) with honest verification labels (`INDEPENDENT_VERIFIED`, `FULL_SEMANTIC_MAIN_ONLY`, `SPOT_CHECKED`) and a strict objective-defect firewall. You can also save per-novel or workspace defaults (`batch.py prefs-set --scope workspace|novel`) and review policy-driven multilingual slang/profanity advisories before exporting.

---

## 6. Output Ownership

UNTW claims no copyright or copyleft over user source texts, glossaries, style guides, or translated outputs solely because they were generated or processed with UNTW. All rights and obligations in the underlying source works, third-party materials, and any output containing substantial portions of UNTW program code remain governed by their respective terms.
