# Stage `W1` — Source Integrity, Chapter Map & Batch Lock (`JOB1_SOURCE`)

- **Redirect Unconfigured Novels:** If `novels/<id>/NOVEL_PROFILE.json` does not exist, pause lightly and route to `/new`.
- **Supported Inputs:** `.txt`, `.md`, `.epub`, `.docx` via stdlib `batch.py convert-source` (XHTML round-trip is `v1.1+`; for `.pdf`, use external optional `markitdown-mcp` per `START_HERE.md`). Stop immediately if PUA font obfuscation (`U+E000..U+F8FF`) triggers `PUA_OBFUSCATION_DETECTED` (exit `3`) and request a cleanly rendered source.
- **Execution Sequence:**
  1. `batch.py start --novel <id> --range <expr> --session <id>` (enforces Bridge Guard atomically if `source_authority_state == "UNRESOLVED"`, reserves disjoint inclusive range in `ACTIVE_BATCHES.json`, captures `authority_snapshot_at_start.json`). Per-batch `--w3-lane`, `--w3-adapter`, `--qa-mode`, and `--review-scope` overrides may be passed here (`switch-w3-lane` remains available before `RAW0` intake). For legacy pre-`v1.1.0` novels lacking `staging/seeded_preset_snapshot/`, run `batch.py init-preset-snapshot --novel <id>` before any future `preset-refresh`.
  2. `batch.py check-source --novel <id> --batch <id> --source <file> --build-map` (lossless encoding check, `DUPLICATE_CHAPTER_HEADING` guard, multilingual VIP stub detection before restoration, and `TITLE_ONLY_GATE` / `BODY_MISSING` classification; pass `--title-only-evidence-receipt <json>` for verified title-only chapters or `--ceo-exclude-receipt`; emits staged `chapter_map_delta.jsonl`).
  3. Commit staged chapter map via `guarded_patch.py commit-deltas --stage-context w1`.
- **Gate W1 (`grilling`):** Confirm edition pin, any `TITLE_ONLY`/`BODY_MISSING` exclusions, and batch scope (`[Recommended Default]` labeled) before entering `W2`.
