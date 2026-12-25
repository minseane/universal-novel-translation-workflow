# Stage `W2` — Context-First Terminology, Continuity & Translator Delivery (`JOB2_TERMINOLOGY`)

Independent QA · `core/workflow/subagents/independent-qa-reviewer.md` + `core/workflow/subagents/qa/w1-w2.md`. Before sign-off, aim for 120 neutral decisions per QA pack, at most 150, fewer for long entries. Store only neutral usage facts in remarks. Lead reconciles collisions across packs.

### From proposal to delivery
Compare agreed IDs, variants, targets and scope with the patch before writing and the returned `terms` after WAL readback. Resolve `needs_research` before approval. If only the parts of a slash label occur in source, separate distinct readings or use variants for one meaning. Return source doubts with locations to W1 notes before translation.

Master v2 owns current decisions. Use `approved` for A, `branch_b_watchlist` for B and `branch_c_watchlist` for C. These are item statuses. Keep a complete `usage_note` for B/C including the distinguishing cue. Preserve senses, their IDs and conditions. Example update to an existing entry
```json
{"op":"update","canonical_id":"EXAMPLE","source":"影","decision_status":"branch_c_watchlist","usage_note":"Use Shadow for the character and shadow for an object blocking light.","senses":[{"sense_id":"name","usage_type":"proper_noun","meaning":"Shadow"},{"sense_id":"shadow","usage_type":"ordinary_word","meaning":"shadow of a tree"}]}
```
Only v1 reads `w4_watchlist` from the batch. An explicit empty list differs from omission. Preserve historical snapshots and issued packets. In v2 ignore the old list and staging/w2_decisions.json. Before RAW0 recheck affected delivery inputs. A replacement `--style-file` must carry all applicable guidance.

Use `read_parts` first. Consult `window.json` only for gaps or suspected drift. Open as many assigned `read_parts` together as the host can return intact. Read in order and resume at any cutoff. When the host omits role content, Main supplies the role path and the missing craft sections.

In window.json each integer in terms points into shared_terms in the same file, starting at zero. Read entries in chapter order.

Cover every chapter including headings. Miners settle clear cases and pool difficult questions by identity, sense and edition. Research each once. Main opens disputed scenes and cross-checks competing interpretations that change the result. Present all proposals clearly, one directly or many in a readable table. Wait for approval. A maps directly. B keeps the main rendering plus ordinary-use guidance. C stays conditional in the brief. Inspect the actual app files.

`python -B untw.py patch term --novel demo --add --source 星川 --target Hoshikawa --category character.name`

One entry, several renderings. Hoshikawa → Captain Hoshikawa

python -B untw.py patch term --novel demo --update --source 星川 --target "Captain Hoshikawa" --from-chapter 101

Narrow with --through-chapter, --edition-id, --sense-id or --condition. “From now on” concerns future work. When a flat delivery crosses a boundary, preserve both readings in the brief and review in context.

`W2` turns real source scenes into locked project knowledge and delivers the exact guidance each downstream translator or reviewer actually receives.

---

## 1. Research First, Normalize Second

Keep 2A independent. Pool competing senses with anchors that distinguish them. Read large 2B and QA files through the last complete row in consecutive ranges. Consult CANON_STYLE for missing guidance. For disputed inherited usage compare equivalent scenes rather than voting by frequency.

1. **Read the Entire Locked Range (Including Chapter Titles):**
   - Read 100% of the `W1`-locked chapters, including every chapter title, the matching preceding continuity tail (exact novel and edition; using real text at `posted_reader_relpath` when prior chapters live in `history/posted_readers`), relevant active decisions, and `W1` carry-over doubts.
   - NEVER raw-read a large `MASTER_GLOSSARY.json` or long history file into chat. Use:
     - `python -B untw.py batch slice-window --novel <id> --batch <id> --mode w2-source --chapters <expr> --out-dir <dir>` (use read_parts first, manifest `window.json` + bounded source/glossary context);
     - `python -B untw.py batch glossary-query` (`--cursor`, `--expected-authority-sha`, full senses/guards/remarks, unspaced CJK/JA/Thai matching);
     - `python -B untw.py batch pending-terms` only for an actual lookup (longest-match masks known Master entries).
   - Workers MUST see actual sentences and speakers even on sentences with zero glossary hits. Titles, regex and reduced rows are leads only. State any unread range and resume there. Main need not reread fully reviewed windows.
2. **Capture in Context & Group Research:**
   - For compounds or revisions, check window terms first. Query the base name or alias for that edition and chapter. Check the matching entry’s `remark`, `senses` and conditions against the scene and `CANON_STYLE.md`. A substring alone does not identify an entity.
   - Record forms, variants, sense, proposed target and distinguishing cues. Group by entity and sense. In 2B, miners (or Main when working alone) check every case needing outside evidence on the authorized web, without a term cap. Use only short public queries. Main reports unresolved access or tool gaps to the user.
   - Compare true names, official titles, roles, nicknames, impostors, homonyms, parodies, and ordinary-word senses. Track **both directions of address** (`A -> B` ≠ `B -> A`), self-reference, quoted speech, role transitions, and chronology. Compare like directions across scenes. Distinguish a change in tone from a change of address before carrying a project note into translation.
   - Leave genuinely unknown attributes (such as unconfirmed gender) blank rather than guessing. Keep high-impact terms even if they appear only once; omit one-off ordinary expressions that are better handled directly in the scene.
3. **IP & Canon Verification:**
   - For IP/fandom works, pin the exact work, entity type, edition, and target language. Check authoritative official sources when accessible; cross-check secondary sources when evidence is weak or conflicting.
   - A song title is not an organization name merely because the strings resemble each other. Official canon does NOT automatically erase an author's deliberate parody or a user's explicit preference. State plainly when something could not be verified — NEVER invent verification flags or overrides to force a command through.
4. **Updating Established Entries & Alias Hygiene:**
   - Before modifying an existing entry, search longer compounds, aliases, substring-contained names, Traditional/Simplified (`zh-Hant`/`zh-Hans`) or Kanji/Hanja variants, and active decisions. Paginate further whenever additional overlaps may affect the scene — never treat page 1 as exhaustive.
   - **Longest-match locates where to inspect; it does NOT adjudicate meaning.** Preserve the same `canonical_id` when adjusting an existing entry's scope.
   - **Pipe `|` Hygiene (Same Entity Only):** Join variants with `|` ONLY when they refer to the exact same canonical entity under the active adapter's contract — never bundle distinct entities on one row.
5. **Independent review before sign-off.** Review even Main-only work. Exempt only isolated 1–2 term questions outside a batch or unchanged batches with no recurring open issues. Zero new terms does not exempt outstanding research. For old windows missing IDs, query the observed form or regenerate the affected slice. Send original w2-source windows, active CAST, proposed decisions, IDs, senses and scope without advocacy. Reviewers compare window terms including shared_terms against proposals for omissions, open SOURCE, query the glossary and independently check suspect sources online where authorized. Disclose missing tools and retain drafts. Skipped required checks or fabricated or incorrect evidence warrant NEEDS_FIX. Keep alias families together. Recheck changed families only. Ask the user about genuine taste choices. Follow AGENTS limits.
   - Use `entity.historical_ref` or `lore.culture` for passing references where appropriate. Keep historical figures acting in the story in the cast.
   - Separate additions and updates. Report the matching key, submitted versus expected counts and confirmed review coverage. Recheck related forms after a target changes.
   - Send web notices, image anchors, shared title stems and plain-text emphasis choices with the affected W3 chunks.
6. Use the novel’s frozen source, target and genre choices. Open the corresponding sections of `presets/source_languages/<code>/qa_guide.md`, `presets/target_languages/<code>/style_guide.md` and `presets/genres/` as needed. Preserve project overrides. Preserve deliberate wordplay. Distinguish titles, divine address and register shifts. Never freeze unexamined slang as an exception.
7. **Prevent Drop-Off at Aggregation (`reduce-staging`):**
   - Standardize worker records on `op: "new_term"` and `op: "adjust_master"` with `term_source` (`batch reduce-staging --novel demo --batch C1_5 --stage w2 --inputs ... --out ...` also reads known legacy spellings such as `master_adjustment`).
   - Use the reduced file directly as the proposal input instead of rebuilding lists by hand. Address missing details and conflicts in `resolve_first` before presenting. Include `canonical_id` for `adjust_master` and `ordinary_senses_note` for B/C. Transfer approved cues to `usage_note`. Use `reduce-staging --emit-2b-packs` with a staging output, up to 65 roots per research pack. Check references back to all scenes. Preserve status, sources and conditions. Keep only attested source forms in variants, without editorial advice. A homepage or an unopened redirect alone cannot verify a name. Check the specific entry or keep the question open.
   - Cross-check drop-prone items — **chapter-title names, aliases, recurring names, conflicting address forms, and protected exceptions** — against the reduced output. Do NOT create a mandatory rejection ledger for every skipped word, and do NOT treat every absent string as a defect.
   Match **qa_id and verbatim source** against the same packet. Isolate mismatches and resolve identity in scene. For updates and merges inspect the destination Master record too. Compare both fields before combining usage notes. Keep complete conditions without log text or slicing by length. Test variant substitution in context.

   Delta ≤ 1. Submit the actual converted rows about to be written from **all changed packets**, including secondary ones, plus removals and merges with factual grounds. Split by load within that round.

   - After approval, filter the reduced data to the decisions the user accepted. For `patch term --novel demo --patch-file <file.jsonl>`, map `new_term` to `add`, `adjust_master` to `update`, `term_source` to `source` and `proposed_target` to `target`. Example line `{"op":"update","source":"星川","target":"Captain Hoshikawa","from_chapter":101}`. If setting `source_variants`, include existing valid aliases. Observed chapters are evidence, never an inferred starting point. Keep open questions in the proposal.
8. **Continuity Milestones for `W3`:**
   - For returning characters, even with no new terms, compare active CAST with a similar scene in the current Reader of the same edition when the seam is insufficient. Separate address in each direction from narrative reference. Keep chapter cues for role changes, reveals, public/private shifts and subplot boundaries as you read.
   - After each miner wave, Main merges material cues into **Relationships and narrative reference** in the existing W2 proposal draft on disk. Reopen it on resume. Keep term JSONL separate. No extra operation or register.
   - At W2 sign-off show a short **Relationship | Usage in scene | Evidence/limits** table only for new pairs, missing precedent or changes in effect. Use `patch relation` for each attested direction. Group only identical conditions and preserve valid intervals.

---

## 2. One Decision, Multiple Projections
Group source_variants only when both meaning and translation coincide. Separate titles with different renderings.
Give each approved sense one rendering. Keep valid prior evidence. Absence of a reminder alone does not establish verification. Keep literal slashes in names. In remark replace only resolved reminders with a traceable source for that sense, evidence of author coinage or an explicit user choice. Preserve lore, chapter milestones, biography and active conditions. Keep longer evidence separate. When preparing the patch and reading back terms after WAL, match each claimed user choice to a specific instruction for that term. Blanket approval verifies neither sources nor individual choices.

Keep the proposal in active staging and drive the review Markdown, project commit, and downstream projections from that **exact verified proposal plus user edits**.

- **Pre-Gate Labeling & Markdown Report:**
  - Label everything explicitly as **proposed** before user sign-off.
  - Use a real sentence and short scene cue for each unresolved meaning. Explain the consequence and recommend a translation in everyday language. Group repeats and surface all consequential changes. For open worldbuilding terms with two viable renderings that differ in tone, compare a source-flavored rendering with a localized one and briefly justify the choice. Skip personal names, transliterations and settled canon.
  - Show all new entries including conditional readings omitted by flat apps. Keep internal labels and commands out of the proposal. List each item once. Link a readable table when long and discuss real choices in chat.
  - When the user approves verbatim, apply that exact proposal and confirm in chat; if the user edits items, update all dependent projections before delivery.

| Downstream Consumer | Required Content & Projection Discipline |
|---|---|
| **Project** | Names, voice, scope, conditions, locks and usage belong to `MASTER_GLOSSARY.json`. Use `CAST_RELATIONS.json` for directed pairs, canon for conventions and examples, lore for pitfalls and references by ID. |
| **Lane A · Flat External Apps** (`tbl`, `ainiee`, `linguagacha`, `galtransl`, `generic_csv_md`, `custom`) | `Branch A`: clear mappings. `Branch B`: use a flat entry only when safe throughout the range, carry ordinary and conditional readings in guidance. `Branch C`: omit unconditional short-form auto-replacement; retain unambiguous longer compounds. Use the app's supported style channel (`STYLE.yaml` / brief) and forward unrepresentable conditions with sample sentences to `W4`. Never demote `Branch B` to `Branch C` just to clear a warning. |
| **Lane B · Direct (`agent_direct`)** | After approval and checked writes on Master v2, use `python -B untw.py integrity verify-w2-delivery --novel N --batch B` for Direct. Verify source, edition, unresolved research and conditions before W3. No external package is needed. `batch w3-next` builds `brief_<sha16>.md` from canon and the approved sample. The input carries scoped terms and relationships. Check B/C, exceptions and CAST in the actual issued files. Keep aliases, exceptions, `profanity_policy` and anti-patterns available. Resolve conflicting old guidance before dispatch. |
| **W4 Bilingual & Independent QA** | Index by source context and both target sides; carry competing senses, negative guards, useful remarks, locks, milestones, app caveats, and provisional terms; collapse duplicate display; permit lookup outside the slice; NEVER feed fixer justifications to Independent QA. |

---

## 3. Delivery Generation, Inspection & Lookup Rules

### External apps

All bundles include SOURCE_CLEAN.txt. The last three include TRANSLATOR_BRIEF.md for reference. Import only approved style guidance. Skip empty tables and review global replacements and flagged rows before use.
| App | Files and fields | Style |
|---|---|---|
| TBL | BATCH_GLOSSARY.json: name, source_lang, target_lang, terms[] (category, source, target, gender?) | STYLE.yaml → translation |
| AiNiee | prompt_dictionary.json (src,dst,info), exclusion_list.json (markers,info), pre_translation.json & post_translation.json (src,dst,info?) | Writing Style |
| LinguaGacha | glossary.json (src,dst,info,regex=false,case_sensitive=true), text_preserve.json (src: JS regex giu,info) | Retain base instructions in custom prompts. Custom text protection ignores case |
| GalTransl | gt_input: TXT. GPT字典.txt (source TAB target TAB note), preDict.txt & postDict.txt (source TAB target) | translation_guideline.md (project), keep Basic.md |

On update or empty import, check the enabled table and one actual row against the installed version’s docs or sample. Correct the import if the file matches. For one independently importable extra or changed file, keep the package intact. Check the extra against the sample and deliver outside deliveries and ZIP, explicitly outside verification. Explain unsupported mandatory bundles. Never edit Core.

If one flat table suffices, preserve existing work. Before RAW0, switch only if needed via batch switch-w3-lane --novel ID --batch B --lane external_adapter --adapter custom (this batch only). At W2 create or reuse novels/<id>/custom_adapter.json from the sample (format csv/tsv/json_array, filename, columns with header and field mapping both source and target, keep include_style_md=true). Project to a fresh directory, compare filename, UTF-8, columns, delimiter, a tricky row and style before verification. Sync the config separately with book data on Drive as authorized. After RAW0 binding, preserve it and apply changes to future batches only.

- **External App Delivery (`project-w2-delivery` & `verify-w2-delivery`):**
  - Project packages via `python -B untw.py integrity project-w2-delivery --novel <id> --batch <id> --out-dir <dir> [--style-file <file>]` (uses `load_adapter` and `serialize_delivery` — use declarative JSON only, never executable mappers).
  - Verify external packages via `python -B untw.py integrity verify-w2-delivery --novel <id> --batch <id> --out-dir <dir> [--out-zip <zip>]` (subsumes legacy `verify-w2-zip`; validates real TBL ZIP packaging when `--out-zip` is used, required files, source match, and representable senses per adapter).
  - Read the generated brief alongside the flat glossary: flat apps apply replacements without full context and can still misrender polysemy — test both senses on a sample or route sensitive passages to Direct.
- **Same-Workspace Direct (`agent_direct`):**
  - Preserve local source and approved decisions. Do not create dummy deliveries or intermediary contracts. Verify the real packet before translation. A check-only preview cannot certify its contents.
  - When transferring work to another host/device, include the actual content that host lacks.
- **Inspect What the Translator Actually Receives:** On initial delivery, after any decision change, or after switching lanes, open the emitted output (glossary/brief/sample window) and confirm that the intended meanings, conditions, and `Branch C` guidance actually arrive at the translation point — never infer delivery from item counts or synthetic receipts.
- **CAST & Exact-Text Lookup Rules:**
  - Generate `# CAST & RELATIONS` strictly from **real characters present in the scenes**: never fabricate substring ghosts (e.g., extracting `Manmon` from `Akmanmon`), never drop speaking characters because their name overlaps an ordinary word or lacks confirmed gender, and route any app-limit overflow to the exact scenes where those characters speak.
  - Keep `term_source` verbatim with nullable variant lists, script awareness, and word-boundary safety — never blanket case-fold, NFKC-normalize, or stem glossary keys. Fuzzy matching may suggest candidates, but disambiguation requires opening the scene.
- **Optional lore research.** Check the exact service, account, material and action authorized for this novel before sharing anything. Never sign in automatically. Verify claims against the source.
- **Interrupted-Dispatch Reconciliation (`RESUME FIRST — RE-DISPATCH LAST`):** After quota/429, timeout, or compaction during mining, check **(1) live runtime/CLI sessions -> (2) worker transcripts -> (3) valid staging JSONL files** before re-dispatching; resume existing sessions in place and never re-mine completed chapter windows.

Main translates flat new_term → add and adjust_master → update after source review. Recheck 0-hit against variants and edition. Leave uncertain IP names for research, never approved. Use an open category and evidence-based gender when supported. 
`patch term --patch-file` (JSONL)
```jsonl
{"op":"add","source":"雨木","target":"Amaki","category":"entity.character"}
{"op":"update","canonical_id":"T1","source_variants":["雨木君"]}
```

At W2 sign-off state the selected route, direct translation or external app. Ask only if unresolved.

Only add attested aliases with the same meaning and rendering. Retain valid older variants absent here. Separate differing honorifics, titles, model generations and short names. Show revised existing entries first. Require deprecated_targets (stale_target, replacement, source_exact, rationale) only for obsolete targets. Keep valid intervals in uses. Write one clean remark. Apply add/update after approval. Finish W2 and recommend a fresh W3 session without batch close.

Before external delivery verify the actual style and cast outputs, including custom info columns. Keep aliases, gender, voice and current directional conditions wherever still needed. Avoid future disclosures and remove only equivalent details that the app really receives.

Before compaction, record open questions by chapter, scene, options and status in the current draft or one staging note if needed. On resume reconcile each until resolved or escalated.

Preserve attested first use, source excerpts and open research through conversion. Check warning_count and related terms. Reconcile legacy_verify_ids by ID before sign-off.

In 2A read the whole slice, headings and legacy_verify_ids without web search. Mark sense, evidence location, aliases and needs_research even for risky singletons. Main pools with reduce-staging by identity, sense and edition using one-based rows in research_packs referring to rows_file. Keep homonyms distinct. In 2B one owner checks all open questions per root, starting with target community usage and checking original, official sources and context. Skip 2B when nothing needs research.
Use a lead and split review by load, including legacy debt, contradictory notes and applicable B/C coverage before delivery. For bulk patch term capture stdout bytes once, inspect all warnings and related ID pairs and compare returned terms in groups. Never repeat a write after truncated display.
