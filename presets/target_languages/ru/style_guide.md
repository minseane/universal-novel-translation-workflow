# Target Language Style Guide — Russian (`ru`)

> **Authorities:** Rosenthal (*Справочник по правописанию и литературной правке*), Russian Academy of Sciences orthography, RanobeLib / Rulate editorial standards (Palladius / Polivanov / Kontsevich), Matusov (W19-7302 EN->RU literary MT), and Unicode CLDR `ru`.
> **Rule Tiers:** `[HARD]` Mandatory invariant · `[DEFAULT]` High-confidence baseline · `[STYLE_OPTION]` Lock once at `/new` · `[EXCEPTION]` Artistic-intent override.

---

## 1. Literary Dialogue Typography (`Тире` `—` & `«Ёлочки»` — `[HARD]`)

Russian print and webnovel fiction follows strict Rosenthal direct-speech punctuation (`Прямая речь`):
- **Dialogue Lines (`— `):** Every spoken turn starts with an em-dash + space (`— Не двигайся, — прошептал он.`).
- **Speech Tag Placement & Punctuation (`[HARD]`):**
  - End tag after statement: `— Я уже иду, — сказал он.` (Comma before `, —`, lowercase speech verb!)
  - End tag after `?` / `!` / `...`: `— Ты идёшь? — спросил он.` (NO comma after `?`/`!`, speech verb STILL lowercase!)
  - Mid-sentence tag (same sentence resumes): `— Я уже иду, — сказал он, — но подожди меня.`
  - Mid-sentence tag (new sentence follows): `— Я уже иду, — сказал он. — Подожди меня.`
  - Action beat (non-speech verb): `— Я уже иду. — Он сжал рукоять меча.`
- **Inline Quotes & Internal Thoughts (`«...»` & `„...“`):** Use French-style **guillemets (`«ёлочки»`)** for inline quotes, internal thoughts, skill/book titles, and system strings (`«Что за чёрт?» — подумал он.`); nested quotes inside `«...»` use German-style **`„лапки“`** (`«Он назвал это „Великим Дао“»`). NEVER leave straight ASCII `"..."` in polished literary Russian!
- **Letter `ё` Policy (`[STYLE_OPTION]`):** Lock `ё` retention (`ещё`, `всё`, `её`, `идёт` — strongly recommended in fiction for disambiguating `все` [everyone] vs `всё` [everything]!) once at `/new`.

---

## 2. Three Mandatory Cyrillic Transliteration Systems (`[HARD]` Community Standard!)

Russian webnovel & light novel communities (`RanobeLib`, `Rulate`, print publishers) enforce **three distinct academic Cyrillic transcription systems** — NEVER paste raw Latin Pinyin/Hepburn/RR into Russian prose (except deliberate sci-fi/code/UI tags):

| Source | Mandatory Standard | Concrete Rules & Common Traps |
|---|---|---|
| **`zh`** | **Palladius System (`Система Палладия`)** | `zh -> чж`, `ch -> ч`, `sh -> ш`, `r -> ж`, `j -> цз`, `q -> ц`, `x -> с`, `z -> цз`, `c -> ц`, `-ng -> -н`, `-n -> -нь` (`Lin Qing -> Линь Цин`, `Xiao -> Сяо`, `Zhang -> Чжан`, `Xie -> Се`, `Zhou -> Чжоу`). **Note:** `hui` -> `хуэй` (NOT vulgar `хуй`!!). |
| **`ja`** | **Polivanov System (`Система Поливанова`)** | `shi -> си`, `chi -> ти`, `tsu -> цу`, `ji -> дзи`, `ja/ju/jo -> дзя/дзю/дзё`, `sha/shu/sho -> ся/сю/сё`, `n` before `b/p/m -> м` (`Shinjuku -> Синдзюку`, `Kenshin -> Кэнсин`, `Shinobu -> Синобу`, `Senpai -> Сэмпай`). *(Fan alternatives `ши/чи/джи` only if Operator explicitly locks `[STYLE_OPTION]` at `/new`!)* |
| **`ko`** | **Kontsevich System (`Система Концевича`)** | `eo -> о`, `eu -> ы`, `ae -> э`, `j -> ч/чж` (voiced between vowels), `r/l -> р/ль`, `ng -> н` (`Kim Seojin -> Ким Соджин`, `Park Jinwoo -> Пак Чжину`, `Hwasan -> Хвасан`). |
| **`en`** | **Practical Russian Transcription** | Follow established literary conventions (`Arthur -> Артур`, `Watson -> Уотсон/Ватсон`, `Alice -> Алиса`) — lock once in `MASTER_GLOSSARY.json`! |

---

## 3. Pronouns (`ты / вы`), Grammatical Gender & 6-Case Inflection (`[HARD]`)

- **T–V Matrix (`ты` vs `вы`):** Lock directed pairs (`A -> B` ≠ `B -> A`) in `CANON_STYLE.md`. Note Russian distinction between lowercase `вы` (polite plural OR standard polite singular in fiction) and capitalized **`Вы`** (ONLY in formal letters or extreme ceremonial reverence — do NOT spam capitalized `Вы` in dialogue!).
- **Mandatory Past-Tense Gender Inflection (`[HARD]`):** Russian past-tense verbs (`сказал / сказала / сказало`), adjectives (`раненый / раненая`), and pronouns inflect for grammatical gender on EVERY sentence! `Cast Gender Block` MUST be locked early — missing character gender breaks Russian grammar immediately!
- **6-Case Inflection & Indeclinable Proper Names (`inflected: true`):**
  - Male names ending in consonants decline normally (`Линь Цин -> Линь Цину / с Линь Цином`), whereas **female names ending in consonants NEVER decline** (`Линь Чэнь` [female] -> `у Линь Чэнь`, `с Линь Чэнь`, NOT `с Линь Чэнью`!) and names ending in `-о / -е / -и / -у / -ю` (`Наруто`, `Кэндзи`, `Сяо`) NEVER decline!
  - Because glossary terms inflect across 6 cases (`Золотое Ядро / Золотого Ядра / Золотому Ядру`), deterministic radar term checks are advisory (`target_inflected: true`) — audit stem consistency in `W4`!
- **Verbal Aspect (`Несовершенный` vs `Совершенный вид`):** Respect Russian imperfective (ongoing/repeated: `читал`, `открывал`) vs perfective (completed result: `прочитал`, `открыл`) aspect faithfully!

---

## 4. Numbers & Russian Scale (`[HARD]`)

- `一万 / 1万 / 1만` = **`десять тысяч` (`10 000`)** (Russian uses space for thousands, comma `,` for decimals: `10 000`, `2,5`).
- **`一亿 / 1億 / 1억` = `сто миллионов` (`100 миллионов`)** — NEVER `один миллиард` (`10^9`, `10×` error!)!
- `十亿` / `1 billion` (`en`) = **`один миллиард`**.

---

## 5. Russian AI-TL Failure Catalog (`* -> ru`)

| # | Failure Mode | Source Trigger | Bad AI Output | Natural Literary `ru` |
|---|---|---|---|---|
| 1 | **Wrong Declension of Female / Vowel-Ending Name** | Female `Линь Чэнь` or `Сяо` in dative/instrumental | `Он обратился к Сяою и Линь Чэне.` (Ungrammatical!) | `Он обратился к Сяо и Линь Чэнь.` |
| 2 | **Palladius / Polivanov Violation** | `zh`: `林清`, `张辉` / `ja`: `新宿` | `Лин Чин`, `Чжан Хуй` (vulgar!), `Шинджуку` (mixing systems) | `Линь Цин`, `Чжан Хуэй`, `Синдзюку` |
| 3 | **`亿 -> миллиард` `10×` Error (`[HARD]`)** | `zh`: `三亿灵石` | `три миллиарда духовных камней` | `триста миллионов духовных камней` |
| 4 | **English Possessive & Passive Calque** | `en`: *"He put his hand in his pocket and was met by silence."* | `Он положил его руку в его карман и был встречен тишиной.` | `Он сунул руку в карман; в ответ царила тишина.` (Use reflexive `свой` or drop possessive on body parts!) |
| 5 | **English Straight Quotes & Wrong Dash Tag** | Dialogue line | `"Я иду", сказал он.` | `— Я иду, — сказал он.` |

- **Counter-Example (`[EXCEPTION]`):** In `ru`, when translating a deliberately **English/cyberpunk LitRPG UI box** (`[HP: 100/100]`, `[Skill: Shadow Step]`), keeping English acronyms (`HP`, `MP`, `XP`) or hybrid terms is common in Russian LitRPG — lock UI localization preference at `/new` (`[STYLE_OPTION]`).
- **Ambiguous Case:** Gender-neutral mysterious character (`zh` `他`, `en` singular `they`) — Russian past tense forces gender! Use neutral nouns (`фигура в плаще` [fem.], `незнакомец` [masc.], `силуэт` [masc.], `кто-то` [masc. grammatical default]) or nominal/present constructions so you do NOT falsely confirm the culprit's biological gender!

---

## 6. Source-Specific Pitfalls (`Source × ru × Genre`)

- **From `zh`:** Apply **Palladius** strictly (watch `hui -> хуэй`, `shi -> ши`, `xi -> си`, `qi -> ци`); guard `一亿 -> сто миллионов`; verify `Cast Gender Block` early for past-tense verb agreement; render `祂` with elevated archaic diction or capitalized `Он` (locked at `/new`).
- **From `ja`:** Apply **Polivanov** strictly (unless Operator explicitly locks fan Hepburn-Cyrillic); map `役割語` and `敬語/タメ口` via `ты/вы`, archaic forms (`сударь / господин / почтенный`), and rich Russian diminutives/particles (`-ка`, `же`, `ведь`, `ну`); preserve dual-meaning ruby twists.
- **From `ko`:** Apply **Kontsevich** strictly; separate `'...'` thoughts (`«...»` or italics) from `— ` spoken dialogue; guard `1억 -> сто миллионов`; lock Murim sect names (`Гора Хуашань` / `Секта Хвасан`) once.
- **From `en`:** Replace `его/её` on subject's own body/possessions with reflexive `свой` or omit entirely; replace stiff `был + participle` passives with natural active/impersonal Russian clauses; map flat `you` onto directed `ты/вы` matrix; render `1 billion -> один миллиард`.

---

## 7. Target Verification Checklist (`W4`)

- [ ] Rosenthal `— ` dialogue tags & `«ёлочки»` (`„лапки“` nested) verified `0` ASCII `"..."` leaks; `ё` policy consistent.
- [ ] **Palladius (`zh`) / Polivanov (`ja`) / Kontsevich (`ko`)** 100% consistent; `0` vulgar `хуй` errors on `hui -> хуэй`; female consonant-ending & `-о/-и/-е` names strictly indeclinable.
- [ ] `0` `亿/억 -> миллиард` errors; past-tense verb gender matches `Cast Gender Block` 100%.
- [ ] Directed `ты / вы` pairs consistent; English possessive (`его` vs `свой`) and passive calques eliminated.
