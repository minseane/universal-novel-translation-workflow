# UNTW 3-Dimensional Preset Library (`presets/`)

The 3D Preset Library (**Source Language × Target Language × Genre**) is UNTW's domain-knowledge backbone. It separates deep linguistic, editorial, and genre craft from the language-neutral Python Core so novel translations stay accurate and idiomatic while runtime prompts stay lean (**Zero-Bloat ≠ Zero-Knowledge**).

## Precedence, Zero Auto-Drift & Long-Arc Cold-Shelf Retrieval

1. Use the source for story facts and the user's choices for presentation. Identify the edition, source language, target variety, audience and genre. Use `preset-list` to find suitable references. Confirm important choices against the scene.
   *(Regional BCP-47 tags such as `es-419`, `pt-BR`, `zh-Hant` fall back to base presets `es`, `pt`, `zh` while preserving the exact BCP-47 tag in exports and `dc:language`.)*
2. During setup compare a representative passage with one that resists the obvious default. A court title might be a joke in a game lobby. Preserve the speaker's intent and register. Record only relevant decisions in the project. Existing snapshots can explain past choices.
3. At W2 and W3 return to the applicable language or genre note if the text changes direction. Use [rare cases](RARE_CASE_INDEX.md) for a specific problem. Preserve prior decisions across library updates unless a change is authorized.
4. **3D Rule Tiers (`[HARD] / [DEFAULT] / [STYLE_OPTION] / [EXCEPTION]`):**
   - `[HARD]`: Factual, numeric, polarity, script/RTL, or integrity invariants.
   - `[DEFAULT]`: High-confidence linguistic/genre defaults overridden by Observed Source or Operator Choice.
   - `[STYLE_OPTION]`: Legitimate editorial choices (e.g., honorific policy, dialogue quote marks, regional variant) locked once at `NEW`.
   - `[EXCEPTION]`: Explicit artistic-intent overrides preventing mechanical rules from erasing deliberate roughness, ambiguity, irony, or parody.

## Directory Layout (Strictly 3 Orthogonal Dimensions — No `pairs/` Explosion)

- `source_languages/{zh,ja,ko,en,_template}/` (`hygiene_patterns.json` + `qa_guide.md`): raw platform traps, encodings, OCR maps, pro-drop/honorific/polysemy analysis, and source-side AI-TL Failure Catalogs.
- `target_languages/{en,vi,zh,ja,ko,es,id,pt,ru,th,fr,de,ar,tr,it,hi,_template}/` (`profile.json` + `style_guide.md`): CLDR-aligned script/RTL/word-spacing/punctuation/capitalization metadata, magnitude false friends, transliteration standards, target-side AI-TL Failure Catalogs, and `## Source-Specific Pitfalls` per source language (`zh/ja/ko/en`).
- `genres/{fantasy_xianxia_xuanhuan,light_novel_isekai_litrpg,urban_modern_romance_sliceoflife,historical_military,scifi_mystery_thriller,mythology_horror_supernatural,generic_prose,_template}.md`: 100% language-neutral genre seeds (`1 primary_genre` + up to `2 secondary_mixins`) with 3D cross-dimension interaction guidance.
- Preserve personal choices with the book. Keep older user presets as historical material for comparison.
