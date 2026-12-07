# Claude Code Bridge — UNTW

Read `AGENTS.md` and `.agents/rules/untw-safety-invariants.md` in full before executing any workflow command (`/new`, `/clean-source`, `/w1`..`/w6`, `/level`, `/compare`, `/save-edits`, `/wiki`, `/upgrade`).

- Canonical rules & command map: `@AGENTS.md`
- Safety invariants: `@.agents/rules/untw-safety-invariants.md`
- Skills: `.agents/skills/untw-*/SKILL.md`
- Generated Claude subagents: `.claude/agents/*.md` (synchronized via `python -B tools/sync_agent_bridges.py --check`)
- Interrupted-dispatch rule: **RESUME FIRST — RE-DISPATCH LAST** (`runtime sessions -> read-only transcripts -> disk receipts`; never restart resumable sessions or assume peer QA covered an interrupted stream).
