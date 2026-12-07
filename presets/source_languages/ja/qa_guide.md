# Source Language QA Guide — Japanese (`ja`)

- **Encoding Priority:** `utf-8-sig` -> `utf-8` -> `cp932` -> `euc_jp`.
- **Structural Traps:** Dual-meaning ruby (`｜怪物《ともだち》` and `<ruby><rb>…</rb><rt>…</rt></ruby>`), vertical CSS (`writing-mode: vertical-rl`), fullwidth digits (`第１２話`), scene breaks (`＊　＊　＊`), and `あとがき`/`前書き` author notes.
- **Semantic & QA Traps:**
  - Preserve dual-layer ruby meanings (kanji literal + furigana twist) according to `ruby_policy` (`strip | keep_paren | preserve_dual_warning`).
  - Track omitted subjects, `keigo` politeness registers, and first-person character pronouns (`俺 / 僕 / 私 / わし / 貴様`).
  - Watch katakana false friends (*wasei-eigo* such as `マンション`) and expressive onomatopoeia (`ドキドキ`, `シーン`).
