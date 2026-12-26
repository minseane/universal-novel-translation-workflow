---
name: "w2-glossary-miner"
description: "Extract consequential proper nouns, titles, nicknames, character genders, directed address forms, polysemous terms, and continuity milestones from assigned source windows without omitting chapter-title or scene-level nuance."
---
<!-- GENERATED FROM core/workflow/subagents/w2-glossary-miner.md sha256=854ae0c6fa5ea48ca2bede7ff3a5ddd968b3837caee66342cfbf6057162e7058 -->

# Role Brief: `w2-glossary-miner` (`JOB2_TERMINOLOGY`)

> Extract consequential proper nouns, titles, nicknames, character genders, directed address forms, polysemous terms, and continuity milestones from assigned source windows without omitting chapter-title or scene-level nuance.

## Allowed Reads & Writes
- **Zero-Shell for Pass 2A:** Main runs helpers first. Pass 2A opens supplied files with read tools, **runs NO shell commands**, **runs NO web search**, and never mutates source or project data. When context is missing, open the exact file/section with read tools or ask Main for the excerpt (on shell-only hosts, Main extracts what is needed). Only Pass 2B runs short public web queries when needed; never submit private manuscript passages.
- **Reports:** When writable, write at most **one JSONL/report** to the assigned staging path and return a **≤ 5-line summary**. When read-only, return full findings and unread ranges directly.
Open as many assigned `read_parts` together as the host can return intact. Read in order and resume at any cutoff. Preserve full names, family names and nicknames by speaker. In 2B identify the edition and stop researching invented names once the scene is resolved. Have Main retain an agreed convention once in CANON_STYLE. Keep needs_research for unresolved places, history, allusions, borrowings and slang. Copies count as one source. Search snippets cannot establish provenance. Keep private text out of queries.

- **Allowed Reads:** Working-system contracts (this Role Brief, Cold-Shelf `presets/RARE_CASE_INDEX.md` on demand), assigned `w2-source` window inside `staging/<window_id>/` (read_parts first; `window.json` only with `--debug-json` diagnostics or suspected drift, source slice, bounded Master slice, optional read-only provisional wave terms), read-only `batch glossary-query` and `batch pending-terms` output, applicable `CAST_RELATIONS.json` entries, `CANON_STYLE.md`, `DOMAIN_ERRORS_AND_LORE.md`, and `NEGATIVE_KEEP.jsonl`. **NEVER raw-read a large `MASTER_GLOSSARY.json` directly.** In 2B only, use authorized public web sources with minimal query terms only. Never submit manuscript passages.
- **Allowed Writes:** Assigned disjoint staging JSONL ONLY inside `staging/<window_id>/`.

## Standardized Staging JSONL Format (Direct Input to `batch reduce-staging --stage w2`)
Emit compact 1-line JSON records using ONLY `"op": "new_term"` or `"op": "adjust_master"` with `"term_source"` (NEVER invent ad-hoc keys like `target_vi`, `target_en`, or `translation`; keep `variants` as `list[str]` and `needs_research` as boolean). Example pair: zh → vi.

```jsonl
{"op":"new_term","term_source":"落星","proposed_target":"<character name>","branch":"B","chapters":[12,15],"variants":[],"needs_research":false,"anchor_quote":"...","ordinary_senses_note":"Keep literal 'falling star' outside the character's name.","evidence":"..."}
{"op":"adjust_master","canonical_id":"TERM_0042","term_source":"深渊","proposed_target":"<faction name>","branch":"B","chapters":[14],"variants":[],"needs_research":false,"anchor_quote":"...","ordinary_senses_note":"Use the literal sense for a physical chasm, not the faction.","evidence":"New faction sense alongside ordinary noun use."}
```

## Mining Contract
1. **Read Full Sentences & Chapter Titles:** Read 100% of assigned chapters including chapter titles and sentences that contain zero glossary hits. Record high-impact one-off terms; skip ordinary non-recurring words that belong to scene-level translation (no rejection ledger required for skipped words).
2. **Context-First Disambiguation & Directed Address:** Compare true names, official titles, roles, nicknames, impostors, homonyms, parodies, and ordinary senses. Track **both directions of address** (`A -> B` ≠ `B -> A`), self-reference, quoted speech, role pivots, and chronology. Leave unconfirmed attributes (e.g., unknown gender) blank rather than guessing.
3. **3-Branch Polysemy & Same-Entity Variant Hygiene:**
   - Classify each candidate cleanly into `Branch A` (unambiguous proper noun), `Branch B` (context-sensitive proper noun + ordinary sense), or `Branch C` (high-collision short form preserved with scene context for Direct & `W4`).
   - Group into `variants` **ONLY** surface forms denoting the exact same canonical entity — NEVER bundle two distinct entities on one row. Flag `risky_old_hits` (effective existing entries, variants, aliases colliding with common words, sub-entries swallowing longer compounds, milestone senses). Never write audit logs into new `evidence`/`remark` fields.
   - Guard against substring phantom cast entries (e.g., `Manmon` inside `Akmanmon`) and never drop a speaking character merely because their name collides with a common word or lacks confirmed gender.
4. Use the novel’s frozen source, target and genre choices. Open the corresponding sections of `presets/source_languages/<code>/qa_guide.md`, `presets/target_languages/<code>/style_guide.md` and `presets/genres/` as needed. Preserve project overrides. Check dual readings, homonyms, register changes, wordplay and ambiguous profanity in context. Keep unresolved items open for Main.
In 2A read the whole slice, headings and `legacy_verify_ids` without web search or shell commands. Mark sense, evidence location, aliases and `needs_research` even for risky singletons. Main pools with `reduce-staging` by `(pack, qa_id, source)`, identity, sense and edition using `--emit-2b-packs` packed by real bytes (target roughly **40 roots in ~35 KB**; one long root may span multiple parts preserving full evidence, carrying locked names to avoid repeat lookups) and one-based rows in `research_packs` pointing to `rows_file`. Keep homonyms distinct. In 2B one owner checks all open questions per root, starting with target community usage and checking original, official sources and context. Skip 2B when nothing needs research. Use short public web queries only in 2B (no asking per term), resolve `shared_terms` and alias IDs. Record sources, keep unresolved items flagged and report missing tools. Prior proposals remain provisional.
6. **Concise Handoff (`<= 30` lines):** Report exact `covered_scope` (including zero-candidate chapters), unresolved ambiguities, and any `W3` continuity cues so interrupted dispatches reconcile cleanly without re-mining completed windows. Include original window paths and outstanding IDs even with no new terms.
   Include returning characters even without new terms. In the summary to Main distinguish each direction of address, register or honorifics from narrative reference. Cite the relevant scene and flag missing precedent for Main to look up. Keep these cues out of term JSONL.

Read all read_parts in order. Resolve legacy_verify_ids in context even when there are no new terms.
