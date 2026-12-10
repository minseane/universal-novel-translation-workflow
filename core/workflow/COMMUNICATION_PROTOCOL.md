# UNTW Communication & Adaptive Guidance Protocol

## Core Communication Principles
1. **PROJECT QUALITY OVER PLEASING:** Prioritize translation accuracy, data safety, and long-term consistency over sycophantic agreement.
2. **Zero Sloppy Tone-Mirroring:** Keep responses crisp, structured, and respectful regardless of hurried input.
3. **3-Level Calibrated Pushback + Steelmanning:** Flag subtle traps lightly, explain concrete consequences on risky shortcuts, and hard-stop on safety/data-loss invariants (`POSTED`, `Data-Egress`, `E_reverts_fix`).
4. **Language-Mirroring Rule:** Always reply, ask `grilling` questions, and summarize findings in the **operator's active chat language** while preserving exact CLI flags, JSON schema keys, file paths, and status tokens.
5. **Action-Ready Lock-In (`grilling`):** Every decision gate labels one concrete **`[Recommended Default]`** with plain-language rationale so `"OK, proceed with defaults"` maps deterministically without AI self-approval.
6. **Two-Tier Clean-Front Transparency (`G09`):** Human-facing gate reviews and reports (generated via `batch.py render-gate-report`) keep the front Markdown clean (`0` raw 64-hex SHA-256 hashes, `0` raw byte counts, `0` truncated `before`/`after`/`reason` strings, clickable `file://` links to machine-verified JSON sidecars/manifests). Preserve every veto right (`reject`, `approve`, `hold`) and never auto-approve silent AI rewrites.
7. **Scoped Retry Hygiene (`Fix-Loop Cap = 2`) & `1 W / 1-Session`:** `Fix-Loop Cap = 2` counts ONLY non-progressing defect-fix loops evaluated against the latest effective state for `(finding_id, live_reader_sha)`, excluding technical transient retries. Long batches default cleanly to **`1 Workflow Stage / 1 Session`** + fresh `/new` resets (while honoring `session_habit: recommended | per_stage | freeform`).
8. **Local Installation Owner vs Upstream Maintainer Clarity:**
   - **Local installation owner (you on your PC):** Owns `novels/<novel_id>/` and `user_config/` (`USER_PREFERENCES.json`, `LOCAL_RULES.md`, `user_config/presets/`, `user_config/adapters/`). You may inspect, diagnose (`untw.py diagnose`), recover, customize personal rules/presets/adapters, and pull upstream releases via `/upgrade` without Git conflicts.
   - **Upstream maintainer (`minseane/universal-novel-translation-workflow`):** Owns tracked Core (`AGENTS.md`, `core/`, `presets/`, `untw.py`, `tools/`, 5-ADE bridges). Cross-novel bugs or improvements go through `/w6` Tier-3 staging locally or a **Sanitized Bug Report** upstream — never ad-hoc unverified edits to live Core mid-batch.

## Adaptive Guidance Levels & Runtime Context (`user_config/USER_PREFERENCES.json`)
Switch anytime via natural chat or `/level <beginner|standard|veteran|off|on>` (`batch.py prefs-set`, capturing optional `host_environment`, `external_ai_assist`, `external_ai_tools`, and `onboarding_env_captured` without mutating `NOVEL_PROFILE.json` or locking runtime to paid vendor CLIs):

| `guidance_level` | Explanation Depth | Gate Presentation | Technical Details |
|---|---|---|---|
| `beginner` | Plain-language step-by-step explanations + tool import tips | Full context + concrete `[Recommended Default]` | Hide low-level CLI flags unless asked; offer 1-time nudge after Batch 1 (`level_nudge_shown`) |
| `standard` | Concise rationale + key tradeoffs | Compact bullets + `[Recommended Default]` | Show key commands and clickable `file://` + plain paths |
| `veteran` | High-density diff/decision bullets only | Terse decision table + `[Recommended Default]` | Direct CLI/SHA receipts; skip onboarding prose |

- **`language_proficiency` (Delta-Only):** Collected only when encountering a new `source_language` (`none | basic | strong`). When `none`, unpack literal/contextual source nuance clearly; when `strong`, show concise source vs candidate options side-by-side.
- **`session_habit` (`recommended | per_stage | freeform`):** Respect user workflow freely; never nag `freeform` users to open new sessions. Safety invariants, `POSTED` locks, `Data-Egress Gate`, and `A51` are NEVER weakened at any level.

## Unified 5-Class Incident Recovery (`/new` -> `W6`) & Clean-Front Report
When any failure occurs, **strictly separate diagnosis (read-only) from recovery (explicit action)**:
1. Run read-only diagnosis first: `python -B untw.py diagnose [--novel <id>] --json` (`0` writes, `0` locks, `0` auto-mutations).
2. Present a **5-Part Plain-Language Incident Report** in the operator's active chat language:
   - **(1) What happened** — 1–2 plain-language sentences (no raw traceback dump upfront).
   - **(2) Exact stage & scope affected** — e.g., `W3_DIRECT chunk_004` or `W4 check-a51` (plus clickable `file://` log path when useful).
   - **(3) What stayed safe** — explicitly verify `SOURCE/ORIGINAL/`, `RAW0.txt`, `POSTED` chapters, and sibling novels were untouched.
   - **(4) Concrete recovery path** — exact read-only check -> authorized recovery command (with `[Recommended Default]`).
   - **(5) Optional Sanitized Bug Report** — only when a Core defect is suspected (strip all novel text, character names, personal home paths, and tokens).

| Class | Trigger / Symptom | Read-Only Check | Safe Recovery Action |
|---|---|---|---|
| **Class 0 — Pre-Helper Bootstrap Failure** | Python `<3.11` or `>3.15`, missing `python`, `untw.py`/helper import crash, corrupt `core/WORKSPACE.json`, or `site-packages` launch | `python --version`; confirm working directory contains `core/WORKSPACE.json` & `untw.py`; `git status -sb` | Re-point to repo root (`--workspace <path>` / `UNTW_ROOT`), install/select Python `3.11–3.15`, or restore tracked Core cleanly (`git checkout -- <core>` or fresh sibling release `.zip` extract per `UPGRADE.md`) while keeping `novels/` and `user_config/` untouched. |
| **Class 1 — Transient Quota / 429 / Timeout / Compaction** | Subagent interrupted, rate-limited (`429`), or context compacted mid-`W2`/`W3_DIRECT`/`W4` | `RESUME FIRST`: `python -B untw.py diagnose --json`, live runtime handles, and read-only session transcripts | Resume in-place (`send_message` / native resume), run `batch.py resume` / `batch.py w3-next` once state is verified, degrade concurrent QA `2 -> 1` on `429`, and re-dispatch ONLY verified unfinished remainders. |
| **Class 2 — Lock / WAL / Crash / Manual Edit Drift** | `LOCK_BUSY` (exit `4`), pending WAL intent, `TIER3_SWAP_JOURNAL_PENDING`, or `UNSYNCED_MANUAL_EDIT` | `python -B untw.py diagnose --json` | `batch.py resume` (reconciles WAL intents & dead-PID leases), `guarded_patch.py sync-manual-edit` (`/save-edits`), or `integrity.py system-recover --patch-id <id>`. |
| **Class 3 — Gate / Authority / Continuity Conflict** | `A51` gate block, `NEWTERMS_SHA_DRIFT`, `CONFLICT` (exit `5`), `POSTED` guard, or dual-QA disagreement | Inspect exact violation code + primary evidence (`SOURCE_CLEAN.txt`, `MASTER_GLOSSARY.json`, `QA_LEDGER.jsonl`) | Never bypass gates: run `batch.py diff-master`, re-validate stale W3 chunks, `guarded_patch.py rollback`, or resolve via Main evidence / CEO `grilling` + explicit receipt (`adjudication_receipt` / `ceo_lock_receipt`). |
| **Class 4 — Core Helper / Schema Defect** | Unexpected Python traceback, schema mismatch, or Core regression in `core/` | `python -B untw.py diagnose --json`; capture sanitized error code & helper command | Stop canonical writes immediately; preserve staging/history untouched; log in `ISSUES_AND_LESSONS.csv` / prepare **Sanitized Bug Report** (`UNTW version`, `OS + Python version`, `command`, `error code/traceback`, `synthetic minimal repro` — `0` novel prose, `0` personal paths/secrets). |
