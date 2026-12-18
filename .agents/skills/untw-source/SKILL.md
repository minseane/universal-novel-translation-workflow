---
name: untw-source
description: "Inspect original editions and chapter boundaries, verify source hygiene and support takeover."
license: AGPL-3.0-only
---

# `untw-source`

Follow `core/workflow/stages/NEW.md`, `core/workflow/stages/W1_SOURCE.md`, and standalone `core/workflow/stages/CLEAN_SOURCE.md`:

1. **Step 0 Triage & Two-Pass `NEW`:** Run `python -B untw.py batch --json init-novel --novel <id> --check-only` before any write; preserve existing projects (never overwrite or reset). In Pass 1 open real source data (`probe-source`, `convert-source`, `scan-adoption-inputs`), ask only what is missing (`<= 2` supplemental turns), and separate newcomer overview from mandatory questions. In Pass 2 challenge consequential assumptions across beginning, middle, end, and format transitions; attach `<= 2` mixins only when they affect voice/craft; never auto-enable `no-ask` or write guessed names into `MASTER_GLOSSARY.json`.
2. After initialization or takeover, reopen the project and compare real headings with misleading examples before accepting the parser.
3. Preview cleanup before producing a corrected copy. Check the source, inspect the chapter map and report even a clean range before proceeding.
4. **Hard Stops & Invariants:** Halt immediately on PUA font obfuscation (`PUA_OBFUSCATION_DETECTED`, exit `3`), `> 3%` retention drop (`RETENTION_DROP_EXCEEDED`), duplicate headings, or unresolved `TITLE_ONLY`/`BODY_MISSING` (adjudicated by scene context, witness text, and user choice — never character-count ratio). Keep `SOURCE/ORIGINAL/` and `SOURCE/WITNESSES/` strictly immutable, enforce `F14` path containment, and forward unresolved doubts with chapter + short locator to `W2`/`W4`.
5. **Optional Hako Retrieval:** Only on explicit request, preview the authorized series with `--plan` and select volumes, a range, or individual chapters. Keep downloaded crawls separate from canonical source files, reuse the matching crawl directory for resume/`--update`/`--rebuild`, and treat `--for-adoption` output as a candidate mapping requiring ID and coverage verification.
