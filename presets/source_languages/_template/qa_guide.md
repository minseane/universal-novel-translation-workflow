# Source Language QA Guide — Template

Copy this folder to `user_config/presets/source_languages/<iso_code>/` (personal reusable preset) or propose via Tier-3 human-reviewed PR to `presets/source_languages/<iso_code>/`:

- **Schema Compliance:** Validate `hygiene_patterns.json` against `PRESET_SOURCE_LANGUAGE.schema.json`. Every regex in `heading_regex`, `noise_line_patterns`, and `author_note_patterns` MUST compile cleanly, resist ReDoS backtracking, and pass a `0%` false-positive Retention check on authentic story prose.
- **Required Craft Sections in `qa_guide.md`:**
  1. Raw platform ecosystem & scraping traps (encodings, watermarks, author notes, special formatting)
  2. Encoding fallbacks, OCR digit maps & `false_heading_hints`
  3. Grammar, pro-drop, tense & POV traps
  4. Pronouns, honorifics, hierarchy & gender conventions
  5. Proper nouns, homophones/polysemy & loanword false friends
  6. Numerals, units, currencies, idioms & slang
  7. Onomatopoeia/SFX & dialogue/inner-monologue boundaries
  8. Source-Specific AI-TL Failure Catalog (with concrete Right / Wrong / `[EXCEPTION]` Counter-Example / Ambiguous Case)
  9. 3D Cross-Dimension interaction notes & W2–W4 Shift-Left Verification Checklist
- **Privacy & Provenance:** Zero private novel titles, character names, personal paths, or copied copyrighted style guides.
