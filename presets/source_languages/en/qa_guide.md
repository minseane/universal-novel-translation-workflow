# Source Language QA Guide — English (`en`)

- **Encoding Priority:** `utf-8-sig` -> `utf-8` -> `cp1252` -> `latin-1`. Watch for UTF-8/CP1252 mojibake (`â€™`).
- **Structural Traps:** Scraped EPUB non-body pages (`Patreon`, `Ko-fi`, `TOC`, `Copyright`), Roman-numeral or decimal interludes (`Chapter IV`, `Interlude 3.5`), `<hr/>` scene dividers, and LitRPG HTML `<table>` stat blocks.
- **Semantic & QA Traps:**
  - Flat `I / you` pronouns must be mapped onto relationship-accurate pronouns when translating into high-pronoun target languages.
  - Keep narrative tense consistent (past vs present), handle singular `they` accurately, and avoid literal word-for-word phrasal verb calques.
