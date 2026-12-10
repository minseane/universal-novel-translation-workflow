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
- **Stop 2:** Confirms the generated `novels/<id>/` folder (1-time frozen preset seed + preset snapshot for safe future `/upgrade` refreshes, `MASTER_GLOSSARY.json` clean or populated via `new-adoption`), gives external tool tips matched to your `/level`, and hands off to `/clean-source` or `/w1`.

---

## 3. Choosing Your W3 Translation Lane

| Lane | Best For | Supported Formats |
|---|---|---|
| **Lane A (`external_adapter`)** | Large books (`500–5,000+` chapters) using dedicated translators + API keys | `tbl` (3-file bundle), `ainiee` (4 JSON tables), `linguagacha` (flat JSON + `text_preserve`), `galtransl` (TSV `GPT字典.txt`), `generic_csv_md`, or pure declarative JSON `custom` (`user_config/adapters/*.json`) |
| **Lane B (`agent_direct`)** | Pilots, short/medium batches, or ADE subscriptions without external apps | Built-in `w3-chunk-translator` supporting `sequential`, `parallel_frozen`, and `continuous_work_order` (`w3-record` / `--shared-global` / `validate-w3-chunk --check-only`), `prev_scene_v2` bundles, `w3-next --reclaim` resume, and mandatory fresh-context `W4` review (`build-review-pkg`) |

Switch lanes anytime per batch by saying *"Run this batch with Lane B direct translation"* or *"Switch this batch to AiNiee"*.

---

## 4. Three On-Demand Utilities (`0` Overhead Until Called)

1. **Compare Drafts — `/compare <chapters>`** *(or "Compare chapters 1-3 side by side in HTML")*
   - Runs `python -B untw.py batch diff-view --novel <novel_id> --batch <batch_id> --chapters 1-3 --layout stacked` (also supports `--layout html` and `--layout table`).
   - Default `stacked` hides `[RAW0]` automatically when identical to `[READER]`; `html` creates a self-contained, XSS-safe 2-column page you can open locally.
2. **Lock Your Manual Edits — `/save-edits`** *(or "Save the edits I just made to Reader_CURRENT.txt")*
   - Runs `python -B untw.py patch sync-manual-edit --novel <novel_id> --batch <batch_id>`.
   - Protects every manually edited sentence with **`E_reverts_fix`** (`actor: "user_manual_edit"`) so AI reviewers never overwrite your phrasing, while blocking accidental edits to `POSTED` chapters.
   - At the start of `/w5`, if UNTW detects unsynced disk changes, it asks one quick question before exporting.
3. **Export Spoiler-Free Glossary Wiki — `/wiki [up_to_chapter]`** *(or "Export a character wiki up to chapter 50")*
   - Runs `python -B untw.py export glossary-export --novel <novel_id> --up-to-chapter 50 --format md` (when `--up-to-chapter` is omitted, defaults to the latest `POSTED` chapter cutoff; supports `--edition`, `--omit-summaries`, and `--include-legacy-unnumbered`).
   - Exports only public fields (`source, target, category, summary, first_use`), escapes Markdown table separators safely, strips internal notes, and fails closed (`AMBIGUOUS_FIRST_USE`) unless legacy unnumbered terms are explicitly opted in.
4. **Two-Scope Surgical Errata for `POSTED` Chapters (`W5`)**
   - **Scope 1 (in-scope / authorized chapters):** Automatically backs up the pre-edit snapshot under `history/posted_readers/`, applies atomic WAL patches with `--ceo-override-posted --reason "..."` (or legacy `--ceo-republish-receipt` for scripted audits), and supports discrete `--chapters 102,107,144` plus `--publish-only` export (no duplicate `FULL_Reader.txt`).
   - **Scope 2 (older published chapters outside the current batch):** Always scans read-only first (`python -B untw.py radar sweep-posted --novel <id> --term "..."`) and asks explicit user confirmation before expanding edits.

---

## 5. Adaptive Guidance (`/level`), Offline Update Reminder & Optional Tools

- **Adaptive Guidance & Offline Update Reminder:** Say *"Switch to veteran mode"* or `/level beginner|standard|veteran|off|on` anytime. Preferences live in git-ignored `user_config/USER_PREFERENCES.json` and never weaken safety invariants. UNTW also includes a 100% offline (zero network calls) 21-day update reminder checked only between batches (start of `/w1` or after closing `/w5`/`/w6`, never during `/new` or `/w2–/w4`), which resets automatically after `/upgrade` and can be disabled anytime (`prefs-set --update-reminder off`).
- **Rare-Case Cold-Shelf:** For unusual source/formatting situations (mixed-language quotes, stat tables, split scenes, verse, non-standard numbering), your assistant consults [presets/RARE_CASE_INDEX.md](presets/RARE_CASE_INDEX.md) on demand without cluttering normal batches.
- **PDF & Rich Format Inputs:** UNTW's stdlib core handles `.txt`, `.md`, `.epub`, and `.docx` natively (`batch.py convert-source --preview-scope`). For `.pdf` manuscripts, install an optional external `markitdown-mcp` server in your ADE to convert PDF -> Markdown before `/new`.
- **Large Lore / Wiki Query (Optional `nlm` CLI behind `Data-Egress Gate`):** Private novels stay **Local-First by default**. UNTW never auto-runs `nlm login` or uploads files silently. To opt in for a specific novel, create and approve `novels/<id>/staging/egress_consent.json` verified by `python -B untw.py integrity check-egress-consent --novel <id> --service <service_name> --files <relpath>`.
- **Clean-Front Independent Review (`W4`):** Gate reports (`batch.py render-gate-report`) keep human-readable Markdown clean (`100%` of finding IDs and full original/revised wording preserved; technical verification manifests stored separately in JSON). Independent QA defaults to `1` continuous reviewer (hard cap `<= 2`) to eliminate burst rate limits while preserving `100%` coverage.

---

## 6. Output Ownership

UNTW claims no copyright or copyleft over user source texts, glossaries, style guides, or translated outputs solely because they were generated or processed with UNTW. All rights and obligations in the underlying source works, third-party materials, and any output containing substantial portions of UNTW program code remain governed by their respective terms.
