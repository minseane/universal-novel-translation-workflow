---
name: untw-reader-qa
description: Execute UNTW W4 4-Layer Reader & Semantic QA, SPOT_CHECKED vs SEMANTIC_VERIFIED gating, Source-First Anchor Break, Protected Choices, and W5 review.
license: AGPL-3.0-only
---

# `untw-reader-qa`

Follow `core/workflow/stages/W4_READER_QA.md`:
1. Bind `RAW0.txt` via `integrity.py intake-raw0` (2-Stage Verifier), run deterministic Layer-1 `radar.py scan` (including policy-driven multilingual `explicit_profanity` advisory), and slice semantic windows via `batch.py slice-window --mode w4-semantic [--radar staging/radar.jsonl] [--wave-hints ...]` (`radar_window_index.json` is `INDEX_ONLY_NOT_SEMANTIC_SUBSTITUTE`; check `untw.py context-budget --json` under **Q3 Workload-Aware Warm-Reuse**: prefer medium cold windows for L2 semantic sweeps, warm reuse for L3 family hunter & L4 single QA reviewer; verify staging read-only via `reduce-staging --stage w4 --check-only` and `reduce-staging --stage w4-qa`).
2. Respect `full_mode` (`independent_qa_enabled` `ON` default -> `INDEPENDENT_VERIFIED`, `OFF` -> `FULL_SEMANTIC_MAIN_ONLY`), `light_mode + all` (`OFF` forced -> `FULL_SEMANTIC_MAIN_ONLY`), and `light_mode + flagged_only` (`OFF` forced -> `SPOT_CHECKED`: 100% watchlist + >=10% sample, `semantic_verified=false`, auto-escalate L1 blocking).
3. Apply `Source-First Anchor Break`, `4-Bucket Triage`, `Tier 1/2/3` severity, `Chapter Range` pairwise pronoun continuity, `Protected Choices`, `❓` flag, WP-4 slang/profanity fidelity, and `Zero Blind Replace All`.
4. Enforce sticky `CONTAMINATED` protection (never bypassed by `--independent-qa off`), QA2 retirement (`F08`: **1** continuous blind reviewer handle reused across fix rounds `R2/R3...` via native messaging; `Q2 = A` firewall hard-bans `OBJECTIVE_DEFECT` overrides), `Fix-Loop Cap = 2` (`[TRIED & FAILED]`), W4 Gate-1 Tier-2 commit boundary, `0 PENDING` feedback ack, `integrity.py check-a51`, and `F06`/`F09` concise chat reporting. For authorized errata on `POSTED` chapters, patch/export surgically ONLY confirmed lines and chapters (never re-scan old published chapters broadly).

**Inline notes.** Check each `[[note: explanation]]` against the source and its anchor in context. Flag missing, ambiguous or duplicated references and malformed delimiters. Preserve intentional source-language quotations inside notes. Send approved corrections to `untw-file-integrity`. Reader QA never submits a remote change.
