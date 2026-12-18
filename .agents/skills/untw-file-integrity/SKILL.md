---
name: untw-file-integrity
description: "Apply scoped edits, preserve originals and verify actual outputs."
license: AGPL-3.0-only
---

# `untw-file-integrity`

Follow `core/workflow/stages/W5_CORRECTION_EXPORT.md` and `.agents/rules/untw-safety-invariants.md`:
1. Use the active workspace and session, starting every multi-turn W5 pass from the latest file bytes on disk (never Turn 1's snapshot). Preserve the selected edition, `SOURCE`, and actual W2 delivery; verify `RAW0` intake before relying on it. When a long-term naming/term choice settles within authority, update canonical project knowledge immediately rather than letting `MASTER_GLOSSARY.json` and `BATCH_GLOSSARY.json` diverge.
2. Under the shared lock, check actual prior content, path containment, protected fixes, and occurrence-scoped `NEGATIVE_KEEP`. Inspect any pending WAL intent read-only before authorized recovery — never replay on a read.
3. Use `guarded_patch.py apply-reader` (multi-line hunks, explicit user targets, neighboring lines for repeated lines, clean blank/junk line handling), `radar.py sweep-family` (inline patterns or pattern file, concise screen output), and `batch.py glossary-query` / real-parser scene lookup (verified loci, occurrence vs. line counts, continuation cues — no `w5-lookup`). Enforce read -> patch -> verify order before reporting counts or chapter citations; preserve recoverable versions and roll back only matching deltas.
4. Use `export.py w5-export` for scoped single-batch or cross-batch novel-level ranges/lists matching the requested scope. Emit only requested destinations (never overwrite an existing ZIP). Keep author notes by default in publish unless explicitly configured, preserve mid-chapter scene breaks and `inline_notes.py`, and reopen rendered files/EPUB/ZIP to verify order, boundaries, encoding, links, and RTL. Report any excluded chapters and never infer website publication.

**Optional Hako handoff.** Prioritize chapter deletion, single/batch posting, and error-fixing edits equally first, followed by chapter moves and properly anchored notes. Preserve approved note placement and export mode; keep `publish export-bundle` / `publish verify-bundle` separate from remote submission. Follow the Hako section of [AGENTS.md](../../../AGENTS.md) for ID checks, `publish manage` preview, `publish sync --packet`, exact consent before `--apply`, local browser auth, and server readback — stopping on drift or uncertain responses. Never infer `POSTED` from a prepared file.
