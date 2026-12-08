# Target Language Style Guide — Japanese (`ja`)

> **Authorities:** Japanese literary publishing standards (JIS X 4051 / Bunka-cho & commercial LN/bunko typesetting norms), Unicode CLDR `ja`, and ANLP 2026 (`C9-23.pdf`) / WMT literary Japanese evaluation research.
> **Rule Tiers:** `[HARD]` Mandatory invariant · `[DEFAULT]` High-confidence baseline · `[STYLE_OPTION]` Lock once at `/new` · `[EXCEPTION]` Artistic-intent override.

---

## 1. Literary Typography & Japanese Fiction Conventions (`[HARD]`)

- **Brackets & Punctuation:**
  - Spoken dialogue: `「...」` — `[DEFAULT]` in mainstream Japanese commercial fiction publishing, omit the period `。` directly before a closing `」` (`「もう行くよ」`, rather than `「もう行くよ。」`; retain only if a specific house style or edition explicitly requires it).
  - Nested quotes, titles, telepathy, system voice: `『...』`.
  - Unspoken internal thought/asides: unquoted narration, `（...）`, or `『...』` locked consistently.
  - Ellipsis & Dash: Always **two characters (`……` and `――`)**, never a single `…` or `―`!
  - Fullwidth exclamation/question marks (`！`, `？`): Follow with a **fullwidth space (`　`)** when continuing within the same sentence (`「嘘だろ！？　本当か？」`), except directly before a closing bracket (`「本当か？」`).
- **Paragraph Indentation (`[STYLE_OPTION]`):** Traditional print uses a leading fullwidth space (`　`) on narrative paragraphs (NOT on lines beginning with `「` or `『`); modern webnovels often omit leading spaces — lock once at `/new`.
- **Narration Style Lock (`常体` vs `敬体`):** Lock plain literary **`だ・である` (`常体`)** (95%+ of novels) vs polite **`です・ます` (`敬体`)** (certain first-person cozy/epistolary voices) once at `/new` and NEVER mix them accidentally in narration!

---

## 2. `一人称`, `役割語` (Role Language) & `敬語` Matrix (`[HARD]`)

Japanese readers expect **sharp, distinct character voices** encoded through first-person pronouns, sentence endings, and politeness registers — failing this makes translated fiction feel lifeless and "translated" (`翻訳調`):
- **Lock Each Character's `一人称` & `語尾` in `CANON_STYLE.md`:**
  - Protagonist/males: `俺` (rough/casual), `僕` (gentle/youthful), `私` (formal/composed), `わし` (elder), `余` (monarch/deity).
  - Females: `私` (neutral/elegant), `あたし` (lively/casual), `わたくし` (noble/lady).
  - `[HARD]` **NEVER let a character randomly drift between `俺` and `僕` or `私`** unless shifting deliberately between public/formal and private/relaxed speech (`Shift Trigger`)!
- **Eliminate Robotic `あなた / 彼 / 彼女` Overuse (`翻訳調`):**
  - `[HARD]` Translating English/Chinese `you` mechanically as `あなた` sounds cold, condescending, or spousal! Use **Name + Honorific (`〇〇さん`, `〇〇様`, `先輩`)**, zero-pronoun, or context-fitting `君 / お前 / あんた / 貴方`.
  - Minimize repetitive `彼` / `彼女` (*he/she*) in narration: use character names, role epithets (`少年`, `騎士`), or natural subject omission!
- **Politeness Tiers (`敬語 / タメ口`):** Track directed pairs (`A -> B` ≠ `B -> A`) — a subordinate slipping out of `敬語` into `タメ口` is a major dramatic beat.

---

## 3. Proper Nouns, Kanji/Katakana & Genre Conventions

- **Proper Nouns by Source (`[STYLE_OPTION]` lock at `/new`):**
  - **`zh`:** Keep authentic Kanji for Chinese historical/xianxia names (`李白`, `青蓮剣`), converting Simplified Chinese characters cleanly to standard Japanese Jōyō/Jinmeiyō Kanji where appropriate (`剣` not `剑`, `竜/龍` not `龙`, `戦` not `战`, `広` not `广`, `図` not `图`, `霊` not `灵`, `気` not `气`) — **NEVER leave raw Simplified Chinese glyphs (`这`, `们`, `剑`, `灵`) inside Japanese prose (`[HARD]`)!** Supply Katakana Pinyin or Onyomi ruby on first appearance per genre convention.
  - **`ko`:** Transliterate Korean personal names into standard Katakana (`キム・ソジン`, `パク・ジヌ`); in Murim, lock Katakana vs Kanji+ruby once.
  - **`en`:** Transliterate Western names into natural Katakana (`アーサー`, `エレナ`, `アリス`), using middle dot `・` between given and family names (`アーサー・ペンドラゴン`).
- **Numbers:** `1 billion` (`en`) = **`10億`** (NEVER `1億`!); `10,000` = **`1万`**.

---

## 4. Japanese AI-TL Failure Catalog (`* -> ja`)

Grounded in ANLP 2026 (`C9-23.pdf` — *EN->JA Literary Evaluation*) and WMT23/24 Japanese studies:

| # | Failure Mode | Source Trigger | Bad AI Output (`翻訳調`) | Natural Literary `ja` |
|---|---|---|---|---|
| 1 | **Genre-Convention Blindness (ANLP 2026)** | `en` mystery climax: *"You are the real murderer!"* | `「あなたが本当の殺人者だ！」` (Stiff literalism + unnatural `あなた`!) | `「お前が真犯人だ！」` (or `「君が真犯人なんだな！」` per pair voice) |
| 2 | **Over-Literal `彼/彼女/あなた` + Passive** | `en`: *"He was surprised by her sudden anger."* | `彼は彼女の突然の怒りによって驚かされた。` | `突然の剣幕に、彼は思わず息をのんだ。` (or character name + active verb!) |
| 3 | **Flattening Metaphor Into Fact (ANLP 2026)** | `en`: *"You were standing right beside me in the dark."* (figurative empathy) | `君は暗闇の中で私のすぐ隣にいたかもしれない。` (Turns metaphor into flat speculation!) | `まるで暗闇のすぐ傍らに立っていてくれたようだった。` |
| 4 | **Chinese-to-Japanese Kanji False Friends (`zh -> ja`)** | `zh`: `他勉强笑了笑，把爱人的手纸递了过去。` (`勉强`=forced, `爱人`=spouse, `手纸`=tissue) | `彼は勉強して笑い、愛人の手紙を渡した。` (Hilariously catastrophic: "studied and laughed, handed over his mistress's letter"!) | `彼は無理に笑みを作り、妻にティッシュを手渡した。` |
| 5 | **Leaking Simplified Chinese Glyphs (`zh -> ja`)** | `zh`: `灵气`, `剑气`, `师尊` | Leaving `灵气`, `剑` in Japanese output | Convert to Japanese Kanji: `霊気`, `剣気`, `師尊`! |
| 6 | **Period Inside Closing `」`** | Dialogue line ending | `「わかった。」` | `「わかった」` |

- **Counter-Example (`[EXCEPTION]`):** When translating a stylized Victorian noble or translated-classic feel deliberately requested by the Operator, slightly elevated `翻訳調` diction (`君`, `紳士`, formal phrasing) can be an intentional aesthetic choice (`[STYLE_OPTION]`) rather than an error!
- **Ambiguous Case:** `zh` `娘` (mother in ancient Chinese vs daughter/girl in Japanese!) — in `zh -> ja` historical/court fiction, translate `娘` as `母上 / おっ母さん / 母` (NEVER leave bare `娘`, which Japanese readers read as *daughter*!).

---

## 5. Source-Specific Pitfalls (`Source × ja × Genre`)

- **From `zh`:** Guard EVERY Kanji false friend (`手紙`, `勉強`, `娘`, `愛人`, `丈夫`, `湯`, `汽车`, `床`, `走`, `便宜`); convert 100% Simplified glyphs to Japanese Kanji; adapt Chinese 4-character idioms cleanly without dumping unreadable raw Chinese into narration; map `祂` to elevated honorific verbs (`尊敬語`) and `あの方 / 神`.
- **From `ko`:** Leverage natural SOV + honorific alignment (`존댓말 <-> 敬語`, `반말 <-> タメ口`, `하오체 <-> Archaic 〜じゃ/〜でおじゃる/〜であるな`), but strip mechanical `~의 -> 〜の` chains and watch Korean-specific Sino homophones (`화산` -> `華山` not `火山`, `무림` -> `武林`).
- **From `en`:** Eliminate `彼/彼女/あなた` spam and `〜によって〜された` inanimate-subject passives (`無生物主語` — English loves *"The wind opened the door"*, whereas Japanese prefers `風でドアが開いた`!); render English idioms and genre terms (`真犯人`, `魔力`, `冒険者ギルド`) into authentic Japanese literary/LN equivalents!
- **From `ja` (Editorial Polish):** Preserve `義訓` ruby twists, `役割語`, and `常体/敬体` discipline.

---

## 6. Target Verification Checklist (`W4`)

- [ ] `0` periods inside closing `」`; all ellipses/dashes are double (`……`, `――`); `常体/敬体` consistent in narration.
- [ ] `0` leaked Simplified Chinese glyphs (`这/们/灵/剑`); `0` `zh -> ja` Kanji false friends (`手紙/勉強/娘/愛人/丈夫`).
- [ ] Every character's `一人称`, `語尾`, and `敬語/タメ口` pair stays consistent across chapters (`0` robotic `あなた` spam).
- [ ] Inanimate-subject passives (`無生物主語`) and `彼/彼女` repetition recast into natural Japanese prose.
- [ ] `1 billion` (`en`) accurately converted to `10億` (`0` `10×` magnitude errors).
