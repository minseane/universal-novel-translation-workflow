# Target Language Style Guide — Template

Copy this folder to `presets/target_languages/<iso_code>/` to contribute a new target language:
- Set `inflected: true` for morphologically inflected languages (e.g., `ru`, `de`, `pl`, `fi`, `tr`) so W2 adapters emit inflection guidance.
- Set `density_factor` relative to English (`1.0`) and provide 15-20 high-frequency `detection_markers.stopwords`.
- Add `## Source-Specific Pitfalls` subsections per source language instead of creating a 4th directory dimension.
