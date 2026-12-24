# GitHub Copilot / VS Code Agent Bridge — UNTW

Before executing any translation workflow command or modifying repository files, read `AGENTS.md` and `.agents/rules/untw-safety-invariants.md` in full.

- Single source of truth: `AGENTS.md`
- Always-on safety gates: `.agents/rules/untw-safety-invariants.md`
- Follow the requested stage in `core/workflow/stages/`, including W1 for `/clean-source`. Delegate using `core/workflow/subagents/`. Load the two artwork skills only for still images. See `UPGRADE.md` before an update or v1 resumption.
- Generated Copilot agents: `.github/agents/*.agent.md`
- Deterministic CLI entrypoint: `python -B untw.py --help`
- Interrupted-dispatch rule: **RESUME FIRST — RE-DISPATCH LAST** (`runtime sessions -> read-only transcripts -> disk receipts`; never restart resumable sessions or assume peer QA covered an interrupted stream).
