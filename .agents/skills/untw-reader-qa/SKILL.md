---
name: untw-reader-qa
description: Execute UNTW W4 4-Layer Reader & Semantic QA, SPOT_CHECKED vs SEMANTIC_VERIFIED gating, Source-First Anchor Break, Protected Choices, and W5 review.
license: AGPL-3.0-only
---

# `untw-reader-qa`

Follow `core/workflow/stages/W4_READER_QA.md`:
1. Bind `RAW0.txt` via `integrity.py intake-raw0` (2-Stage Verifier) and run deterministic Layer-1 `radar.py scan`.
2. Respect `full_mode`, `light_mode + all` (Tier-1 semantic review), and `light_mode + flagged_only` (`SPOT_CHECKED`: 100% watchlist + >=10% sample, `semantic_verified=false`, auto-escalate L1 blocking).
3. Apply `Source-First Anchor Break`, `4-Bucket Triage`, `Tier 1/2/3` severity, `Chapter Range` pairwise pronoun continuity, `Protected Choices`, `❓` flag, and `Zero Blind Replace All`.
4. Enforce sticky `CONTAMINATED` protection, reuse the same **1** continuous blind reviewer handle (max **2** on large waves) across fix rounds (`R2/R3...`) via native messaging, `Fix-Loop Cap = 2` (`[TRIED & FAILED]`), W4 Gate-1 Tier-2 commit boundary, `0 PENDING` feedback ack, and `integrity.py check-a51`. For authorized errata on `POSTED` chapters, patch/export surgically ONLY confirmed lines and chapters (never re-scan old published chapters broadly).
