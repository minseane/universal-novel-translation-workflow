# AGENTS.md — Universal Novel Translation Workflow (UNTW)

## 1. Identity & Core Principles
**Universal Novel Translation Workflow (`UNTW`)** is a standalone, zero-dependency Python 3.11–3.15 agentic control plane and quality harness (`AGPL-3.0-only`) for long-form multi-language novel translation across any ADE.
- **Language-Neutral Core & Strict Isolation:** `core/`, `presets/`, `.agents/`, `tools/`, and `novels/_template/` stay 100% novel-agnostic and language-neutral. All user novels live under git-ignored `novels/<novel_id>/`; local preferences and custom JSON adapters live under git-ignored `user_config/`.
- **Safety First:** Always enforce [.agents/rules/untw-safety-invariants.md](.agents/rules/untw-safety-invariants.md) (`P0-1` Data-Egress Gate, `P0-2` Cross-OS Lock + WAL, `P0-3` W4/W6 & Tier-3 Quiescence, immutable `SOURCE`/`RAW0`, `POSTED` byte SHA lock, `E_reverts_fix`, zero blind `Replace All`, `Fix-Loop Cap = 2`).
- **Communication & Mirroring:** Follow [core/workflow/COMMUNICATION_PROTOCOL.md](core/workflow/COMMUNICATION_PROTOCOL.md) — reply in the operator's active chat language while keeping exact CLI flags, schema keys, and paths; respect `user_config/USER_PREFERENCES.json` (`/level` Delta-Only); label `[Recommended Default]` at every `grilling` gate.
- **Never Raw-Read Large Authority Files:** NEVER read large `MASTER_GLOSSARY.json` or long history files directly into chat context; always query via `python -B untw.py batch glossary-query` or `pending-terms`.

## 2. Conversational Commands -> Stage Contracts & Real CLIs

| Command | Stage / Role | Primary Contract & Skill | Deterministic CLI Entrypoint |
|---|---|---|---|
| `/new` | Onboarding & 1-time 3D seed | `core/workflow/stages/NEW.md` + `untw-source` | `python -B untw.py batch init-novel \| probe-source \| convert-source` |
| `/clean-source` | 2-phase source hygiene | `core/workflow/stages/CLEAN_SOURCE.md` + `untw-source` | `python -B untw.py batch clean-source --dry-run \| --apply` |
| `/w1` | Source lock & chapter map | `core/workflow/stages/W1_SOURCE.md` + `untw-source` | `python -B untw.py batch start \| check-source` |
| `/w2` | Glossary, Cast Gender & delivery | `core/workflow/stages/W2_TERMINOLOGY.md` + `untw-terminology` | `python -B untw.py batch glossary-query` · `integrity verify-w2-delivery` |
| `/w3` | Lane B direct chunk translation | `core/workflow/stages/W3_DIRECT_TRANSLATION.md` + `untw-direct-translate` | `python -B untw.py batch w3-plan \| w3-next \| slice-window` · `integrity validate-w3-chunk \| merge-w3-direct` |
| `/w4` | 4-Layer Reader & Semantic QA | `core/workflow/stages/W4_READER_QA.md` + `untw-reader-qa` | `python -B untw.py integrity intake-raw0 \| check-a51` · `radar scan \| sweep-family` · `patch apply-reader` |
| `/w5` | Maintenance & multi-format export | `core/workflow/stages/W5_CORRECTION_EXPORT.md` + `untw-file-integrity` | `python -B untw.py export w5-export \| freeze-exports` · `batch mark-posted` |
| `/w6` | Post-close learning & compaction | `core/workflow/stages/W6_LEARNING.md` + `untw-lesson-repair` | `python -B untw.py patch commit-deltas \| compact-history` · `integrity system-stage \| system-apply` |
| `/level` | Switch adaptive guidance level | `core/workflow/COMMUNICATION_PROTOCOL.md` | `python -B untw.py batch prefs-get \| prefs-set` |
| `/compare` | 0-token source/raw0/reader diff | `core/workflow/stages/W5_CORRECTION_EXPORT.md` | `python -B untw.py batch diff-view --layout stacked\|html\|table` |
| `/save-edits` | Lock manual Reader edits (`E_reverts_fix`) | `core/workflow/stages/W5_CORRECTION_EXPORT.md` | `python -B untw.py patch sync-manual-edit` |
| `/wiki` | Spoiler-free glossary export | `core/workflow/stages/W5_CORRECTION_EXPORT.md` | `python -B untw.py export glossary-export --up-to-chapter <N>` |
| `/upgrade` | Safe upstream upgrade | `UPGRADE.md` + `untw-lesson-repair` | `python -B untw.py lint --strict` · `python -B untw.py bridges --check` |

## 3. W4 vs W6 Tier-2/Tier-3 Write Boundary (`P0-3`)
- **In `W4` (strictly after Gate 1 approval):** May commit batch-scoped updates across all 7 Tier-2 files (`MASTER_GLOSSARY.json`, `NEGATIVE_KEEP.jsonl`, `ISSUES_AND_LESSONS.csv`, `CHAPTER_MAP.csv`, `CANON_STYLE.md`, `DOMAIN_ERRORS_AND_LORE.md`, `NOVEL_PROFILE.json`) via `patch commit-deltas --stage-context w4 --gate1-approved`.
- **In `W6` (strictly after `batch close`):** Handles post-W5 feedback queue Explicit Ack, Controlled Self-Pruning (`KEEP | MERGE | REPLACE | RETIRE`), `> 100` compaction rollover, and `NO_PROMOTION` (`0` mutations). Supports `fast_publish_after_w4`.
- **Tier-3 Core Evolution:** Requires `ACTIVE_BATCHES == []` across ALL novels + `.system.lock`; `.py`, `*.schema.json`, and Protected Evaluators MUST stop at `QUEUED_FOR_HUMAN_REVIEW`.

## 4. Orchestration, Interrupted-Dispatch Reconciliation & Verification
- **Single Canonical Writer & Two-Mode Model-Neutral Delegation:** Main orchestrator integrates all canonical files; subagents (`depth = 1` max, briefs in `core/workflow/subagents/`, work order in `core/workflow/WORK_ORDER_TEMPLATE.md`) write strictly to disjoint staging paths (or return read-only findings in transcript). Never hardcode vendor model names or paid external CLIs into UNTW runtime.
- **Interrupted-Dispatch Reconciliation (`RESUME FIRST — RE-DISPATCH LAST`):** After quota/429, timeout, or context compaction during translation (`W3_DIRECT`), glossary mining (`W2`), semantic QA, or Blind QA (`W4`), NEVER restart workers from scratch or re-run completed slices blindly. Reconcile strictly in 3 layers:
  1. **Native Runtime Sessions First:** Inspect live/idle/paused subagent handles, background tasks, and recorded external CLI session handles (`worker_session_ref` / `session_handle`). Resume the existing session in-place using the host/CLI's native resume capability instead of re-spawning from zero.
  2. **Transcript / Message History Second (Read-Only Subagents):** Check subagent transcripts for read-only workers (`w2-glossary-miner`, `w4-chunk-semantic-reviewer`, `w4-blind-reader`, `independent-qa-reviewer`) whose intermediate or completed findings live in chat/transcript rather than on disk — preserve valid findings instead of treating empty disk as missing work.
  3. **Disk State & Receipts Third:** Reconcile `BATCH_STATE.json`, `W3_MANIFEST.json`, `QA_LEDGER.jsonl`, `staging/` outputs (e.g., validate existing `<chunk>_<attempt>.txt` before any `w3-next --reclaim`), and `TASK_RESULT` receipts.
  - **No False Cross-Stream Coverage & Compaction Integrity:** NEVER assume another QA stream (`radar`, `w4-blind-reader`, `w4-chunk-semantic-reviewer`, `independent-qa-reviewer`, or a peer slice) already covered an interrupted independent slice; preserve explicit `(work_order_id, role, slice_scope, session_handle, status)` across compaction. Re-dispatch **only** the unfinished remainder when native resume is genuinely unavailable (`[RESUME_UNAVAILABLE]`).
- **Clean-Host Fallback (`S03_NO_SHADOWING`):** Root `.agents/skills/` holds only the 6 `untw-*` skills; the 5 meta-behaviors (`grilling`, `verification-before-completion`, `critical-thinking`, `problem-solver`, `poka-yoke`) route via [core/capabilities/SKILL_ROUTER.md](core/capabilities/SKILL_ROUTER.md).
- **Truthful Closeout:** Never treat chat summaries alone as canonical authority — reconcile runtime, transcript, and on-disk SHA-256 receipts (`BATCH_STATE.json`, `QA_LEDGER.jsonl`). Distinguish `SEMANTIC_VERIFIED` vs `SPOT_CHECKED`, and `FILE_READY` vs `POSTED`. End every substantial work-turn with `DONE / UNTESTED / NEEDS INPUT`.
