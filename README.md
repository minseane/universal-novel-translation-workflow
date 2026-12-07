# Universal Novel Translation Workflow (`UNTW`)

**An open-source, multi-language, multi-ADE agentic control plane and zero-dependency Python quality harness for translating long-form novels (`100` to `5,000+` chapters) without losing character voices, pronouns, terminology, or published chapter integrity.**

![Universal Novel Translation Workflow Pipeline](assets/untw-workflow-hero.svg)

---

## 1-Minute Start

```bash
git clone https://github.com/minseane/universal-novel-translation-workflow.git
cd universal-novel-translation-workflow
python -B untw.py --help
python -B tools/lint_harness.py --strict
```

Then open this folder in **any AI coding environment (ADE)** — Antigravity, Claude Code, Codex CLI, Cursor, OpenCode, or VS Code / GitHub Copilot — and type:

```text
/new
```

Your AI assistant mirrors your chat language, probes your source book (`.txt`, `.md`, `.epub`, `.docx`), seeds a 3-dimensional preset once (`source language × target language × genre`), and guides you through a clean, gated translation workflow. See **[START_HERE.md](START_HERE.md)** for the full step-by-step guide.

---

## Why UNTW? (Real Problems -> Built-In Solutions)

| Everyday Long-Novel Translation Pain | How UNTW Prevents It Deterministically |
|---|---|
| Character names drift across hundreds of chapters and dialogue flips gender on subjectless lines. | `MASTER_GLOSSARY.json` + **Always-Injected `# CAST - CHARACTER GENDERS` (`<= 80`)** + `S01` Pair-Wise Pronoun Matrix with `Chapter Range` transitions. |
| Dirty scraped EPUBs, legacy `GB18030`/`CP932`/`CP949` encodings, dual-meaning Ruby, or font obfuscation silently corrupt drafts. | Stdlib `probe-source`, `convert-source` v2 (LitRPG tables, `<hr/>`, Ruby policies, PUA hard-stop), and 2-phase `clean-source` (`>3%` drop red-stop). |
| Locked into one translation tool or burning API budgets rewriting already-good paragraphs. | **Dual W3 Lanes** switchable per batch: **Lane A** thin file-contract adapters (`TBL`, `AiNiee`, `LinguaGacha`, `GalTransl`, `CSV/MD`, declarative JSON `custom`) **OR** **Lane B** integrated `agent_direct` (`prev_scene_v2` + attempt reclaim), plus `full_mode` vs `light_mode` (`SPOT_CHECKED`) and 0-token `estimate`. |
| Automated AI reviewers overwrite your manual edits or corrupt chapters you already published. | **`E_reverts_fix`** provenance guard (`/save-edits`), **`POSTED`** raw byte SHA-256 locks, **Cross-OS Lock + WAL crash recovery**, **`RESUME FIRST — RE-DISPATCH LAST`** 3-layer session reconciliation, and Level-3 `freeze-exports`. |
| Private drafts accidentally uploaded to cloud tools, or repo upgrades wiping out local stories. | Code-enforced **`Data-Egress Gate`** (`egress_consent.json`), strict git-ignored `novels/` + `user_config/`, and allowlisted `/upgrade`. |

---

## Dual W3 Translation Lanes (Best of Both Worlds)

- **Lane A — External Translation Tools (Recommended for `500–5,000+` chapters via metered API keys):** UNTW prepares clean sources, locked glossaries, Cast Gender Blocks, and style briefs for **TranslateBooksWithLLMs (`tbl`)**, **AiNiee (`ainiee`)**, **LinguaGacha (`linguagacha`)**, **GalTransl (`galtransl`)**, **Generic CSV/Markdown (`generic_csv_md`)**, or your own **pure declarative JSON (`custom`)** format — zero daemon bloat, zero vendor lock-in.
- **Lane B — Integrated Agent Translation (`agent_direct` / `W3_DIRECT`):** Ideal for quick pilots, small-to-medium batches, or multi-ADE subscription quotas using a single worker role (`w3-chunk-translator`), 6-layer KV-cache `prev_scene_v2` bundles, `attempt_id` reclaim on quota drops, and mandatory handoff to fresh-context independent `W4` review.
- **Switch Freely:** Change lanes or adapters per batch without recreating your novel.

---

## Conversational Commands & Real CLI Entrypoints

Type natural requests or conversational keywords in any supported ADE; deterministic Python 3.11–3.15 stdlib commands back every gate:

| Keyword | What It Does | Backed By (`python -B untw.py ...`) |
|---|---|---|
| `/new` | Onboard novel, probe source, 1-time 3D preset seed | `batch init-novel \| probe-source \| convert-source` |
| `/clean-source` | 2-phase source hygiene (`--dry-run` -> `--apply`) | `batch clean-source` |
| `/w1` | Lock batch range, verify lossless source, build chapter map | `batch start \| check-source` |
| `/w2` | Mine glossary (`glossary-query`), Cast Gender Block, verify delivery | `batch glossary-query \| pending-terms`, `integrity verify-w2-delivery` |
| `/w3` | Plan, claim/reclaim, validate & merge Lane B chunks | `batch w3-plan \| w3-next \| slice-window`, `integrity validate-w3-chunk \| merge-w3-direct` |
| `/w4` | 2-Stage `RAW0` intake, dynamic multilang radar, 4-layer QA & Gate A51 | `integrity intake-raw0 \| check-a51`, `radar scan \| sweep-family`, `patch apply-reader` |
| `/w5` | 3-tier maintenance, `POSTED` lock, TXT / Markdown / EPUB 3 / Custom export | `export w5-export \| freeze-exports`, `batch mark-posted` |
| `/w6` | Post-close learning, Controlled Self-Pruning, `>100` WAL rollover | `patch commit-deltas \| compact-history`, `integrity system-stage \| system-apply` |
| `/level` | Switch adaptive guidance (`beginner \| standard \| veteran \| off \| on`) | `batch prefs-get \| prefs-set` |
| `/compare` | 0-token `[SOURCE] / [RAW0] / [READER]` diff (`stacked`, `html`, `table`) | `batch diff-view` |
| `/save-edits` | Lock manual disk edits with `E_reverts_fix` provenance | `patch sync-manual-edit` |
| `/wiki` | Export spoiler-free public character & glossary wiki up to chapter `N` | `export glossary-export` |
| `/upgrade` | Safe upstream upgrade keeping `novels/` and `user_config/` untouched | `lint --strict`, `bridges --check` (see [UPGRADE.md](UPGRADE.md)) |

---

## Self-Evolving, Personalizable & Community-Ready

- **Adaptive Guidance Without Drift:** `user_config/USER_PREFERENCES.json` personalizes explanation depth (`beginner | standard | veteran`) and per-source-language proficiency (`Delta-Only`) without altering novel authority versions.
- **Controlled Self-Evolution:** Recurring lessons promote safely through `W6` (`KEEP | MERGE | REPLACE | RETIRE` + `>100` WAL archival), while Core code, schemas, and evaluators stay protected behind `QUEUED_FOR_HUMAN_REVIEW`.
- **Zero-Dependency Portability:** Runs on **Windows, macOS, and Linux** across **Python 3.11–3.15** (`dependencies = []`, `0` symlinks/junctions, synchronized wrappers for 5 ADEs).

### For Developers & Contributors
Read **[CONTRIBUTING.md](CONTRIBUTING.md)**, **[core/workflow/helpers/CLI_INTERFACE.md](core/workflow/helpers/CLI_INTERFACE.md)**, and **[core/workflow/schemas/SCHEMA_CONSUMER_MATRIX.md](core/workflow/schemas/SCHEMA_CONSUMER_MATRIX.md)**. Every PR runs `lint_harness.py --strict`, `sync_agent_bridges.py --check`, and cross-OS `unittest` on Python `3.11–3.15`.

---

## License & Output Ownership

- **Software License:** GNU Affero General Public License v3.0 only (**`AGPL-3.0-only`**) — see [LICENSE](LICENSE), [NOTICE](NOTICE), and [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).
- **Output Ownership:** UNTW claims no copyright or copyleft over user source texts, glossaries, style guides, or translated outputs solely because they were generated or processed with UNTW. All rights and obligations in the underlying source works, third-party materials, and any output containing substantial portions of UNTW program code remain governed by their respective terms.
