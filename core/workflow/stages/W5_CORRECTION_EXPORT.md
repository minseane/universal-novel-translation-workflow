# Stage `W5` — Multi-Turn Corrections, Scoped Export & Publishing

Independent QA · `core/workflow/subagents/independent-qa-reviewer.md` + `core/workflow/subagents/qa/w5-w6.md`. Send durable knowledge diffs for W6 review before writing. After W4 sign-off deliver the requested Reader and exports. Delivery alone does not close a batch. Skip W5 if no further edits or exports are needed. Always review W6 before closing.

After Reader edits, regenerate affected exports from the current text and verify coverage and contents before delivery or posting. Do not move or delete previous exports or sync Hako automatically.

Search the working Reader range. Expand discovery only with evidence, edit only as authorized and reopen the latest bytes. Use w5-export --use-publish-index only for confirmed one-to-one display labels in this edition, never to merge or split. Internal IDs stay canonical.


Main selects Reader_CURRENT for each requested range in the right edition. Resolve repeated lines with context. Check neighbors and counterexamples after writing. A local wording edit does not change canon. Future reads, edits and exports use the updated text immediately. Leave history and old exports intact. No per-edit copy or automatic publishing. For export only use w5-export directly and open the output to check order and prose.

`python -B untw.py patch apply-reader --novel demo --chapter 1 --before "He nodded." --after "He shook his head."`


## Start with the Request
For export only, leave the `Reader` untouched and never force W4/W6 or prose edits. If a channel needs different quote marks or scene breaks, adjust rendering where possible and preserve the approved reading edition. Distinguish: **(1) change this line only**, **(2) fix this error family in the batch**, **(3) change the translation convention from here onward**, and **(4) format only for the publishing copy**. Also distinguish a translation error, a taste adjustment, a canon revision, and an apparent source error — doubt about the original is a reason to inspect `SOURCE`, never a license to reconstruct it silently.

Work natively in the project's source and target languages. A formal address in narration may turn intimate in private dialogue; check speaker, represented group, listener inclusion, and grammatical agreement when register or plurality shifts. Preserve target script, diacritics, and punctuation conventions; for unspaced scripts, verify segmentation before replacing any substring.

## In-Place Multi-Turn Corrections

For a full terminology audit, start from glossary entries actually present in the requested source range and relevant style decisions. Trace variants in both directions against each current Reader. User examples are starting points. Use the W4 scene method for each family. Report any gaps in source coverage and separate new findings outside the approved edit scope.
1. **Shared W4/W5 Method & Live State:** Apply the shared W4/W5 scene-first editing method ([W4_READER_QA.md](W4_READER_QA.md)) directly to the user's request. Keep a reader-aware session across multiple turns; when switching sessions, inherit active decisions and the current locus. Do **not** auto-rescan the whole batch or launch full W4 Independent A by default. Start **every** turn from the latest file bytes on disk — never from the snapshot loaded on Turn 1.
2. **Locate Real Passages Without Making the User Memorize Chapters:** From an approximate remembered quote, locate the actual target passage and real chapter, then cross-check `SOURCE`, voice, listener, glossary, and exceptions whenever meaning is affected. Clarify if several similar loci exist and intent points to different edits. If a requested edit contradicts canon, explain the contradiction, recommend a sound option, and honor an informed user choice.
3. **Trace Families Across Both Languages & Respect Scope:** Search both target variants and source phrasings (different surface wording can share a source root while differing in rhythm or intent). Never blindly replace by phrase. Keep unrelated names and senses unchanged. Only flag an out-of-scope occurrence if it is a real related defect. A clear exclusion needs no decision. Track prior edits on the exact same line.
4. **Sync Settled Conventions Immediately:** When a long-term naming or terminology decision is settled within authority, update project authority immediately, sweep derived/compound names, and reconcile remaining affected active usage. Never maintain `MASTER_GLOSSARY.json` and `BATCH_GLOSSARY.json` as two independent truths, and do not wait for W6 while continuing to generate errors. Purely local prose fixes finish right at the sentence; do not write per-turn journals merely to prove you listened.
5. **Ergonomic Tooling & Read -> Patch -> Verify Order:**
   - Use `guarded_patch.py apply-reader` (supporting multi-line hunks, explicit user-selected targets, exact before text, neighboring lines for repeated lines, and clean blank/junk line handling). Use `bulk-replace` only for an unambiguous authorized transformation after full before/after preview and exception review. Honor protected fixes, and occurrence-scoped `NEGATIVE_KEEP`. Preserve earlier exports.
   - Use `radar.py sweep-family` directly with inline patterns or a pattern file, returning concise readable output on screen and saving to staging when needed.
   - Use `batch.py glossary-query` and real-parser scene lookup (do not add a separate `w5-lookup` command), returning verified source/target loci, neighboring paragraphs, occurrence counts distinct from line counts, and explicit continuation cues when paginated — never silently discarding matches after truncation.
   - After patching, reopen and recheck the actual file, neighboring lines, scope, and editorial effect **before** reporting edit counts or chapter citations. Keep any independent review promised for the task, and ask only about unresolved conflicts or additional scope. For a canon revision, show downstream impact, preserve the previous edition, and never overwrite older deliveries or require a new export for a correction-only task.

## Scoped & Cross-Batch Re-Export (`export.py w5-export`)
`export.py w5-export` supports novel-level chapter ranges or explicit chapter lists spanning multiple batches as well as the single-batch path, merging across adjacent batches during render while verifying exact edition, missing or duplicate chapters, holds, and content conflicts before writing.

Match export to the requested Reader, selected chapters, format and note treatment. Re-read the actual text, including manual changes. Use a new directory and, if requested, a new ZIP. A prior deferral grants no permission.

For a requested Google Docs reading copy, follow the [Saved Skill](../../../docs/GEMINI_TASK_USER_SKILL.md) with the selected Reader, chapters and notes. Send the verified link. Exclude links and `.gdoc` shortcuts from file bundles.


```text
python -B untw.py export w5-export --novel Demo --batch C1_3 --chapters 1,3 --publish-only --publish-format plain_txt --note-mode keep --out-dir novels/Demo/batches/C1_3/exports/selected
```

- Support `--publish-range` / `--chapters`, `plain_txt`, `markdown`, `epub`, `custom` templates, split chapters, ZIP, and note modes per destination capability. Account for held/excluded chapters and extras; never silently substitute defaults for custom templates.
- **Author Notes vs. Inline Notes:** `Reader` keeps full content. Publishing exports **keep author notes by default** and strip them only when explicitly enabled by the novel or channel `author_note_policy`. Never blindly truncate from the first horizontal divider/rule to the end of the chapter — identify genuine author-note blocks while preserving mid-chapter scene breaks and main prose after them. Keep ambiguous dividers visible and flag them for review. Distinguish author notes clearly from translator inline notes (`inline_notes.py` / `[[note: ...]]`) and per-destination note rendering.
- Inspect `explicit_profanity_hits` in context; honor chosen intensity, masking, or euphemisms, disclose unresolved platform risks, and never silently censor an export-only file.
- **Post-write verification.** Use verified_readback for file and ZIP checks. Inspect flagged passages and sample new layouts for headings, boundaries, scene breaks, notes, TOC, RTL and ruby as applicable. Reconcile interruptions before retrying. Report only verified outputs.

## Finish, Resume & Optional Publishing

Explain up front which copies will change, why they may differ and why the site may require a wait. Work serially by volume. Review the prose before submission, then compare the remote readback with the approved text, including titles, images and notes. Report delivery, semantic coverage, local differences and unresolved items separately.
Link only checked reading copies. State chapter range, navigation quality, exceptions and remaining work in plain words. Internally: Review W6 before `batch close` after completing an open batch or `--completed draft` if that was the agreed goal. Leave unfinished work available for resume.

For explicit Hako requests, give equal top priority to chapter deletion, single/batch posting, and error-fixing edits, followed by chapter moves and properly anchored notes (keeping existing useful admin commands without adding bloat for rare edge flows). Check the exact site, story, volume, chapter IDs, order, notes, and live remote state; inspect duplicates; show the preview; obtain explicit authorization for the exact changes; keep browser auth local; verify via server readback; and stop on drift or uncertain responses. A local receipt, prior posting record, or Drive save never proves current publication.

Offer to save reusable lessons. Verify the current Drive ID before linking.

After patching and before w5-export, run one radar sweep-family per affected batch with --regex, one --pattern per family using (?i) and boundaries appropriate to the script. Inspect every hit via a fresh --out in staging, including sentence starts and valid exceptions. Only report out-of-scope findings. Preserve exports_dir per CLI_INTERFACE.md.

`publish inspect --series S --category C` lists volumes only. Specify `--book` for chapters. For one novel, host and existing volume, repeat `--packet A --packet B` in order for `publish manage` (create/batch or edits separately) or `publish sync` (updates). Preview the chain and use `--apply` only after exact approval. On interruption inspect the ledger, reconcile uncertain packets individually and preview the rest again. Never blindly retry. Batch rejects HTML including images, notes and lines starting with `***` after left trim. Use HTML create for structured new chapters, escape text with `quote=False` and read back anchors. Edit published chapters in place.

For artwork changes use the [artwork skill](../../../.agents/skills/untw-asset-localization/SKILL.md). Suggest [ImgBB](https://imgbb.com) or another image host when direct links are missing.
Before creating an illustrated chapter, open the supplied link file or use complete pasted links. Check image count, order, direct HTTPS URLs and anchors. Ask only about gaps or conflicts.
Keep layout intact on text edits. Guide layout changes on existing posts through the website. Distinguish user-reported fixes from placement verified by reading Hako back yourself.

Only for a requested single-chapter paste into the Hako body field, omit the title and use one line break between prose paragraphs with no extra blank lines. Preserve deliberate layouts. Leave batch exports unchanged.

Use verified export paths directly. Check links and ZIP contents. Local export grants no publishing permission.

Match the chapter scope and accepted Reader to the relevant export or publishing section of CLI_INTERFACE.md.

Only export and narrow literal mechanical fixes skip prose review. Meaning changes, consequential address edits and family fixes need independent preview review before applying, including valid retentions. Verify the resulting diff.

Small edits and TXT, Hako or EPUB re-exports on v1 use the approved snapshot directly. Do not prompt for migration or create CAST. For a correction involving two meanings, consult W2 on that distinction and return to the requested sentence. Assign independent review for broad meaning changes.

For paste-ready TXT check ambiguous stars, quotations and code against Reader. Preserve meaningful symbols. For exact characters supply the verified original reading copy in scope.
