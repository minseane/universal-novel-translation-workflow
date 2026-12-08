# Target Language Style Guide — Template

Copy this folder to `user_config/presets/target_languages/<iso_code>/` (personal reusable preset) or propose via Tier-3 human-reviewed PR to `presets/target_languages/<iso_code>/`:

- **Schema Compliance:** Validate `profile.json` against `PRESET_TARGET_LANGUAGE.schema.json`. Provide `>= 20` genuine high-frequency non-colliding `detection_markers.stopwords`, CLDR-aligned `punctuation_policy` (`allow_nbsp`, `allow_space_before_exclamation_question`, `soft_em_dash_warning`), `rtl`, `word_spaced`, `case_sensitive`, `inflected`, `chapter_heading_regex`, `chapter_number_regex`, and `magnitude_false_friends`.
- **Required Craft Sections in `style_guide.md`:**
  1. Regional variant lock & orthography authority
  2. Dialogue typography & punctuation rules
  3. Pronoun, honorific, gender & inflection policy
  4. Proper noun transliteration & numeric magnitude rules
  5. Target-Specific AI-TL Failure Catalog (Right / Wrong / `[EXCEPTION]` Counter-Example / Ambiguous Case)
  6. `## Source-Specific Pitfalls` subsections for `zh`, `ja`, `ko`, and `en` (do NOT create a 4th `pairs/` directory!)
  7. Target Verification Checklist (`W4`)
- **Mandatory Fixture Pair:** Include 1 authentic clean literary passage (must trigger `0` radar false positives and pass 2-stage script/stopword + EPUB 3 checks) and 1 trap-seeded passage (must be caught accurately).
