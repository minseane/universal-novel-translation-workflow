# Claude Code Bridge — UNTW

Read `AGENTS.md` and `.agents/rules/untw-safety-invariants.md` in full before executing any workflow command (`NEW`, `clean-source`, `W1`..`W6`, `upgrade`).

- Canonical rules & command map: `@AGENTS.md`
- Safety invariants: `@.agents/rules/untw-safety-invariants.md`
- Follow the requested stage in `core/workflow/stages/`, including W1 for `/clean-source`. Delegate using `core/workflow/subagents/`. Load the two artwork skills only for still images. See `UPGRADE.md` before an update or v1 resumption.
- Generated Claude subagents: `.claude/agents/*.md` (verify via `python -B tools/sync_agent_bridges.py --check`)
- CLI & recovery: `python -B untw.py --help` · read-only `diagnose --json` and `batch resume` · explicit WAL recovery `batch recover --novel <id> --intent <filename>` · release upgrades via `integrity upgrade-zip` / `upgrade-recover` (no retired `system-recover` or update-reminder gates).
- Host permissions: verify real file, shell, subagent, and lookup access on the first task; never infer usability from listed tool names or bypass host confirmations.
- Ownership & QA: one integrator owns canonical writes; W4 runs in a fresh session with bilingual review + full-scope target-only w4-native reading + real baseline-to-candidate Independent QA Option A (separate `w4-blind-reader` retired; never label self-review as independent).
- Interrupted-dispatch rule: **RESUME FIRST — RE-DISPATCH LAST** (`runtime sessions -> read-only transcripts -> disk state & receipts`; never restart resumable sessions or assume peer QA covered an interrupted slice).
