# UNTW 3-Dimensional Preset Library (`presets/`)

Presets seed a brand-new novel **once** during `/new` (`batch.py init-novel`), freezing resolved settings into `novels/<novel_id>/NOVEL_PROFILE.json#effective_config` and `CANON_STYLE.md`.

## Precedence & Zero Live-Link Contract
1. **Observed `Source` Text** always overrides user defaults and presets.
2. **Operator Choices** during `/new` `grilling` override preset defaults.
3. **3D Presets** provide initial defaults along three orthogonal dimensions:
   - `source_languages/<src>/` (`hygiene_patterns.json` + `qa_guide.md`): encoding fallbacks, chapter heading regexes, scraper noise rules, source-side density and markers.
   - `target_languages/<dst>/` (`profile.json` + `style_guide.md`): target-side density, inflection flag, detection markers, punctuation/capitalization defaults, and source-pair pitfall subsections (no 4th directory dimension).
   - `genres/<genre>.md`: base voice/terminology seed (`1 primary_genre` + up to `2 secondary_mixins`).
4. **Zero Live-Link:** Modifying an upstream preset file after `/new` NEVER mutates or drifts an already-seeded novel.
