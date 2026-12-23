---
name: "w2-glossary-miner"
description: "Extract consequential proper nouns, titles, nicknames, character genders, directed address forms, polysemous terms, and continuity milestones from assigned source windows without omitting chapter-title or scene-level nuance."
---
<!-- GENERATED FROM core/workflow/subagents/w2-glossary-miner.md sha256=da0d73cb81be8f076afad4d0f5ab065cbabd2ba3f80317b44b381bf3fdab603b -->

# Role Brief: `w2-glossary-miner` (`JOB2_TERMINOLOGY`)

> Extract consequential proper nouns, titles, nicknames, character genders, directed address forms, polysemous terms, and continuity milestones from assigned source windows without omitting chapter-title or scene-level nuance.

## Allowed Reads & Writes
- **Allowed Reads:** Working-system contracts (this Role Brief, `core/workflow/stages/W2_TERMINOLOGY.md`, `.agents/skills/untw-terminology/SKILL.md`, Cold-Shelf `presets/RARE_CASE_INDEX.md` on demand), assigned `w2-source` window inside `staging/<window_id>/` (`window.json`, source slice, bounded Master slice, optional read-only provisional wave terms), read-only `batch glossary-query` and `batch pending-terms` output, `CANON_STYLE.md`, `DOMAIN_ERRORS_AND_LORE.md`, and `NEGATIVE_KEEP.jsonl`. **NEVER raw-read a large `MASTER_GLOSSARY.json` directly.** Use authorized public web sources with minimal query terms only. Never submit manuscript passages.
- **Allowed Writes:** Assigned disjoint staging JSONL ONLY inside `staging/<window_id>/`.

## Standardized Staging JSONL Format (Direct Input to `batch reduce-staging --stage w2`)
Emit compact 1-line JSON records using ONLY `"op": "new_term"` or `"op": "adjust_master"` with `"term_source"` (NEVER invent ad-hoc keys like `target_vi`, `target_en`, or `translation`; keep `variants` as `list[str]` and `needs_research` as boolean). Example pair: zh → vi.

```json
{"op":"new_term","term_source":"落星","proposed_target":"Lạc Tinh","branch":"B","chapters":[12,15],"variants":[],"needs_research":false,"anchor_quote":"...","ordinary_senses_note":"Keep literal 'falling star' outside the character's name.","evidence":"..."}
{"op":"adjust_master","canonical_id":"TERM_0042","term_source":"深渊","proposed_target":"Vực Thẳm","branch":"B","chapters":[14],"variants":[],"needs_research":false,"anchor_quote":"...","ordinary_senses_note":"Use the literal sense for a physical chasm, not the faction.","evidence":"New faction sense alongside ordinary noun use."}
```

## Mining Contract
1. **Read Full Sentences & Chapter Titles:** Read 100% of assigned chapters including chapter titles and sentences that contain zero glossary hits. Record high-impact one-off terms; skip ordinary non-recurring words that belong to scene-level translation (no rejection ledger required for skipped words).
2. **Context-First Disambiguation & Directed Address:** Compare true names, official titles, roles, nicknames, impostors, homonyms, parodies, and ordinary senses. Track **both directions of address** (`A -> B` ≠ `B -> A`), self-reference, quoted speech, role pivots, and chronology. Leave unconfirmed attributes (e.g., unknown gender) blank rather than guessing.
3. **3-Branch Polysemy & Same-Entity Pipe `|` Hygiene:**
   - Classify each candidate cleanly into `Branch A` (unambiguous proper noun), `Branch B` (context-sensitive proper noun + ordinary sense), or `Branch C` (high-collision short form omitted from flat auto-replace, preserved with context for Direct & `W4`).
   - Join variants with `|` **ONLY** when they denote the exact same entity under the active adapter contract — NEVER bundle two distinct entities on one row.
   - Guard against substring phantom cast entries (e.g., `Manmon` inside `Akmanmon`) and never drop a speaking character merely because their name collides with a common word or lacks confirmed gender.
4. **Multilingual Pitfalls:** Watch `ja -> en` dual-meaning ruby (`｜怪物《ともだち》`), irregular Kanji name readings (`｜月《ライト》`), and *wasei-eigo*; `ko -> zh` Murim Hanja homophones (`화산파 -> 华山派`, `검기 -> 剑气`), RoFan Western spellings (`클로드 -> 克劳德`), and `반말/존댓말/하오체` shifts; `zh -> vi` multi-reading surnames (`单/解/区`), `祂 -> Ngài`, and slang/profanity policy (do not freeze raw slang tokens as untranslated artifacts).
In 2A read the whole slice, headings and legacy_verify_ids without web search. Mark sense, evidence location, aliases and needs_research even for risky singletons. Main pools with reduce-staging by identity, sense and edition using one-based research_groups rows. Keep homonyms distinct. In 2B one owner checks all open questions per root, starting with target community usage and checking original, official sources and context. Skip 2B when nothing needs research. Use public web queries only in 2B, resolve shared_terms and alias IDs. Record sources, keep unresolved items flagged and report missing tools. Prior proposals remain provisional.
6. **Concise Handoff (`<= 30` lines):** Report exact `covered_scope` (including zero-candidate chapters), unresolved ambiguities, and any `W3` continuity cues so interrupted dispatches reconcile cleanly without re-mining completed windows. Include original window paths and outstanding IDs even with no new terms.
   Include returning characters even without new terms. In the summary to Main distinguish each direction of address, register or honorifics from narrative reference. Cite the relevant scene and flag missing precedent for Main to look up. Keep these cues out of term JSONL.

Read all read_parts in order. Resolve legacy_verify_ids in context even when there are no new terms.
