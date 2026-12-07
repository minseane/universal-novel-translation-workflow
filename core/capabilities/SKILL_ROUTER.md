# UNTW Capability & Skill Router (`S03_NO_SHADOWING` + Clean-Host Fallback)

## 1. Six Root Pipeline Skills (`.agents/skills/untw-*`)
Root `.agents/skills/` holds **only** UNTW's 6 domain skills so they never shadow global or plugin skills on any ADE:
1. `untw-source` -> `/new`, `/clean-source`, `W1` (`batch.py init-novel|probe-source|convert-source|clean-source|start|check-source`)
2. `untw-terminology` -> `W2` (`batch.py glossary-query|pending-terms`, `core/workflow/adapters/*`, `integrity.py verify-w2-delivery|check-egress-consent`)
3. `untw-direct-translate` -> Lane B `W3_DIRECT` (`batch.py w3-plan|w3-next|slice-window`, `integrity.py validate-w3-chunk|merge-w3-direct`)
4. `untw-reader-qa` -> `W4` & `W5` review (`radar.py scan|sweep-family`, `batch.py diff-view|mark-reviewed|mark-hold`, `integrity.py intake-raw0|check-a51`)
5. `untw-file-integrity` -> `JOB4_FILE_OPS` (`guarded_patch.py apply-reader|sync-manual-edit|commit-deltas|rollback`, `export.py w5-export|freeze-exports|glossary-export`, `batch.py mark-posted`)
6. `untw-lesson-repair` -> `W4 Pre-Close`, `W6`, `/upgrade` (`guarded_patch.py compact-history`, `integrity.py system-stage|system-apply|system-recover`)

## 2. Clean-Host Standalone Fallback (5 Meta-Behaviors — Zero Shadowing)
Do NOT create duplicate folders for these 5 meta-behaviors inside `.agents/skills/`. If the host ADE provides them globally, invoke them; on minimal/clean hosts, execute these self-contained fallback rules directly:
1. **`grilling`:** At every decision gate (`/new`, `W1`, `W2`, `W4`, `POSTED`/`ceo_lock` override), ask concise, concrete questions with Before/After impact and one labeled `[Recommended Default]`.
2. **`verification-before-completion`:** Never claim `PASS` without running the deterministic Python helper / test command AFTER the last file edit and reporting exact exit codes and counts.
3. **`critical-thinking`:** Actively check counter-examples, `Source-First Anchor Break`, and `Protected Choices` before proposing edits.
4. **`problem-solver`:** Trace recurring chapter defects to root cause (`W1_SOURCE`, `W2_GLOSSARY`, `W3_TRANSLATION`, `W4_PROPOSAL_DRIFT`, `AUTHORITY_DRIFT_POST_UPDATE`) before patching symptoms.
5. **`poka-yoke`:** Enforce fail-closed code gates (`check-egress-consent`, `check-a51`, `E_reverts_fix`, `POSTED` SHA check, `AMBIGUOUS_FIRST_USE`) instead of prose reminders alone.

## 3. Multi-ADE Host -> Rule/Skill -> Conversational Command -> CLI Matrix

| Host ADE | Auto-Loaded Entrypoint | Subagent Wrapper Dir | Conversational Keywords | Deterministic CLI |
|---|---|---|---|---|
| Antigravity | `AGENTS.md` + `.agents/rules/untw-safety-invariants.md` + `.agents/skills/untw-*` | `core/workflow/subagents/*.md` | `/new`, `/clean-source`, `/w1`..`/w6`, `/level`, `/compare`, `/save-edits`, `/wiki`, `/upgrade` | `python -B untw.py <group> ...` |
| Claude Code | `CLAUDE.md` -> `AGENTS.md` + `.agents/skills/untw-*` | `.claude/agents/*.md` | Same conversational keywords | Same `python -B untw.py` |
| Codex CLI | `AGENTS.md` + `.agents/skills/untw-*` | `.codex/agents/*.toml` | Same conversational keywords | Same `python -B untw.py` |
| Cursor | `.cursor/rules/untw-core.mdc` -> `AGENTS.md` + `.agents/skills/untw-*` | `.cursor/agents/*.md` | Same conversational keywords | Same `python -B untw.py` |
| OpenCode | `AGENTS.md` + `.agents/skills/untw-*` | `.opencode/agents/*.md` | Same conversational keywords | Same `python -B untw.py` |
| VS Code / Copilot | `.github/copilot-instructions.md` -> `AGENTS.md` | `.github/agents/*.agent.md` | Same conversational keywords | Same `python -B untw.py` |

## 4. Optional External Tools (Zero Mandatory Core Dependency)
- **PDF Conversion:** Optional external `markitdown-mcp` (documented in `START_HERE.md`; never required for `.txt`/`.md`/`.epub`/`.docx`).
- **Large Lore/Corpus Query (`nlm` / NotebookLM CLI):** Strictly opt-in behind **`P0-1 Data-Egress Gate`** (`integrity.py check-egress-consent` + `novels/<id>/staging/egress_consent.json`). Never auto-login or upload private novels silently.
