# Source Language QA Guide — Chinese (`zh`)

- **Encoding Priority:** `utf-8-sig` -> `utf-8` -> `gb18030` -> `big5`. Stop immediately if PUA font obfuscation (`U+E000..U+F8FF`) exceeds threshold.
- **Structural Traps:** Watch for 2-in-1 chapters (`二合一`), dialogue lines starting with `"第N章..."`, glued headings lacking line breaks, and scraper footers (`（本章完）`, `求月票`).
- **Semantic & QA Traps:**
  - Pro-drop subjects frequently collapse into generic masculine pronouns in raw drafts; check `Cast Gender Block` and `CANON_STYLE.md`.
  - Verify CJK numeric magnitudes: `一万/萬` = 10,000; `一亿/億` = 100,000,000 (not 1 billion).
  - Never guess proper-noun readings from pinyin alone; verify against `MASTER_GLOSSARY.json` and observed context.
  - Keep hedging and uncertainty markers intact (`或许`, `差点`, `未必`).
