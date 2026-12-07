# Changelog

UNTW follows **Epoch-Locked Pragmatic SemVer** and a **3-Tier Release Cadence**:
1. **Tier 1 (Same-Day Hotfix):** Data loss, `POSTED` protection, crash recovery, or security fixes.
2. **Tier 2 (Short-Batch Feature Release):** Major workflow capabilities, new adapters, or language engines after full QA.
3. **Tier 3 (Scheduled Maintenance):** Minor polish, documentation sync, and community presets.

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
- **3D Presets & Multi-ADE Harness:** Complete `source_languages` (`zh`, `ja`, `ko`, `en`), `target_languages` (`vi`, `en`, `zh`), and `genres` (6 packs) seeded once at `/new`, 8 stage docs, 6 root `.agents/skills/untw-*` + Clean-Host Fallback, 5-ADE generated wrappers (`.claude`, `.codex/*.toml`, `.opencode`, `.cursor`, `.github/agents`), `tools/lint_harness.py`, `tools/sync_agent_bridges.py`, Pure-XML Light/Dark Hero SVG, and 3-OS × Python `3.11–3.15` GitHub Actions CI.
