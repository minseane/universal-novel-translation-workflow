# Source Language QA Guide — Korean (`ko`)

- **Encoding Priority:** `utf-8-sig` -> `utf-8` -> `cp949` -> `euc_kr`.
- **Structural Traps:** Chapter labels (`1화`, `제1장`, `[1화]`, `프롤로그`, `외전`), system boxes `[ ]` / `【 】`, informal laughter/crying (`ㅋㅋㅋ`, `ㅠㅠ`), and piracy footers (`무단전재`).
- **Semantic & QA Traps:**
  - Disambiguate Hangul homophones derived from Hanja (verify against genre: martial arts vs modern hunter/dungeon).
  - Track speech-level transitions (`banmal <-> jondaetmal`) carefully across dialogue pairs.
  - Handle English loanwords written in Hangul (`던전`, `헌터`, `스킬`) consistently with `MASTER_GLOSSARY.json`.
