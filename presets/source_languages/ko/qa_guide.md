# Source Language QA Guide — Korean (`ko`)

> **Scope:** Korean webnovels across Hunter/Gate/Dungeon, Regression/Possession (*회귀/빙의/환생*), Murim (*무협/무림*), Romance Fantasy (*로판 / 로맨스 판타지*), Modern Drama, and Academy/Tower fiction from Munpia, Naver Series, KakaoPage, Novelpia, Ridibooks, and Joara.
> **Rule Tiers:** `[HARD]` Mandatory invariant · `[DEFAULT]` High-confidence baseline · `[STYLE_OPTION]` Lock once at `NEW` · `[EXCEPTION]` Artistic-intent override.

---

## 1. Raw Platform Ecosystem & Real-World Structural Traps

1. **Platform Fingerprints (`[HARD]` inspect during `NEW` R1 probe):**
   - **Munpia (문피아) & Novelpia (노벨피아):** Male-skewed fantasy, Murim, Hunter, Academy, Regression. Episodes frequently use bare numeric headers (`1화`, `124화. 제목`, `[124화]`), rapid-fire 1-sentence paragraph breaks for mobile reading rhythm, `작가의 말` author notes, and piracy deterrence footers (`무단전재 및 재배포 금지`).
   - **KakaoPage (카카오페이지) & Naver Series (네이버 시리즈) & Ridibooks (리디북스):** Romance Fantasy (*로판*), Drama, BL, and polished commercial webnovels. Watch `프롤로그` (Prologue), `에필로그` (Epilogue), `외전` (Side Story), `특별편` (Special Episode), and EPUB-embedded volume/part markers (`1부`, `제1장`).
   - **System Windows & Status Panels (`상태창` — `[HARD]`):** Korean Hunter/Tower/LitRPG novels rely heavily on stacked bracket channels: `[ ... ]` or `< ... >` for system notifications/constellation messages, `『 ... 』` or `【 ... 】` for unique skills/titles, `—` or `===` separators for stat blocks. NEVER let heading regex mistake `[알림]` or `[상태창]` for a bracketed chapter header `[1화]`!
   - **Online Community / Chat Slang (`ㅋㅋㅋ`, `ㅠㅠ`, `ㄷㄷ`, `ㅇㅇ`, `ㄴㄴ`):** Common in Hunter/Streamer/Portal community chapters (`헌터넷`, `갤러리` forum threads). Render pragmatic emotion naturally (`lmao / hahaha`, `*sobs*`, *shudders*, `yep`) per target convention — NEVER leave raw Hangul consonants `ㅋㅋㅋ` untranslated in non-Korean prose unless stylistically locked!

---

## 2. Encoding, Spacing & False-Heading Guards

- **`[HARD]` Encoding Fallback Priority:** `utf-8-sig` -> `utf-8` -> `cp949` (Unified Hangul Code — superset of `euc_kr` covering all 11,172 modern Hangul syllables) -> `euc_kr`. Verify `0` `U+FFFD` and watch broken Jamo decomposition (NFC vs NFD Hangul Jamo `U+1100..U+11FF` on macOS exports — always normalize NFC before regex matching!).
- **Dialogue vs Thought Punctuation:** Korean webnovels systematically distinguish `"..."` / `“...”` (spoken dialogue) from `'...'` / `‘...’` (silent internal thought!). `[HARD]` Preserve this spoken-vs-thought boundary — collapsing `'...'` thoughts into spoken quotes causes characters to "say aloud" secrets they only thought!
- **Classic `false_heading_guards`:**
  - System alerts `[시스템 알림]`, `[퀘스트 완료]` (contains brackets `[]`, NOT a chapter!).
  - Quoted references (`“프롤로그부터 이상했어”`).
  - Scene dividers (`***`, `---`, `◈`, `◇`) — preserve as scene breaks, not chapter splits.

---

## 3. Pro-Drop, Topic-Comment Syntax, Gender Neutrality & Tense

1. **Extreme Pro-Drop & Gender-Neutral Third Person (`그 / 그녀 / 그자 / 녀석`):**
   - Korean routinely drops subjects and objects once established. Even when present, `그` (*he / that person*) is historically gender-ambiguous in modern Korean literary prose (documented in PACLIC 2025 *Preserving Ambiguity* studies of GPT models!), while `그녀` (*she*) can feel stiff and is frequently avoided in favor of names, titles, or zero-pronoun!
   - `[HARD]` Maintain `Cast Gender Block` in `MASTER_GLOSSARY.json`; if the Korean author deliberately withholds gender (`그 사람`, `상대`, `녀석`), preserve ambiguity rather than forcing premature `he/she`!
2. **SOV Clause Inversion & Long Pre-Nominal Modifiers (`~하는 / ~했던`):**
   - Korean places the verb, negation (`~지 않았다`), modality (`~일지도 모른다`, `~할 뻔했다`), and speech level at the **very end** of long multi-clause sentences! Translating clause-by-clause before reading the final verb causes catastrophic polarity reversals (affirming something that ends in `~않았다`!).
3. **Narrative Tense (`해라체` Plain Form `~다 / ~했다`):**
   - Korean fiction mixes past (`~했다`) and vivid historical present (`~한다`) inside the same action paragraph. Keep the target language's baseline narrative tense consistent while preserving punchy action rhythm.

---

## 4. Speech Levels (`존댓말 / 반말 / 하오체 / 해라체`) & Kinship Honorifics

Korean social hierarchy is grammatically mandatory on EVERY finite verb (`[HARD]`):

| Speech Level | Korean Marker | Social Context | Translation Impact |
|---|---|---|---|
| **`해라체` (Plain literary)** | `~다`, `~했다`, `~느냐` | Neutral narration; also archaic/authoritative speech | Default narrative voice; in dialogue, signals superiority or archaic authority. |
| **`반말` (`해체` — Casual/Intimate)** | `~어/아`, `~야`, `~지`, `너 / 네가` | Close friends, younger addressees, enemies/contempt, inner monologue | Dropping from `존댓말` to **`반말` (`말을 놓다`)** is a HUGE plot event (intimacy breakthrough OR sudden disrespect/threat!). NEVER flatten! |
| **`해요체` (Polite informal)** | `~어요/아요`, `~예요` | Everyday politeness, strangers, colleagues, polite juniors | Polite but warm; distinguish from stiff corporate/military `하십시오체`. |
| **`하십시오체` (Formal deferential)** | `~습니다/ㅂ니다`, `~십니까` | Military/guild superiors, servants to nobles, formal announcements | Maintain clear formal distance (`sir`, `My Lord`, formal `vous`/`Sie`/`вы`/`tôi – ngài`). |
| **`하오체 / 하게체` (Archaic/Murim)** | `~하오`, `~구려`, `~하게`, `~네` | **Murim martial artists, historical peers, elders to younger peers** | `[HARD]` Signature voice of Korean Murim! Render with dignified archaic/chivalrous register (never modern casual slang!). |

- **Kinship & Social Titles (`오빠 / 형 / 언니 / 누나 / 선배 / 아저씨 / 아줌마 / -님 / -씨`):**
  - `오빠` (female -> older male), `형` (male -> older male), `언니` (female -> older female), `누나` (male -> older female) encode **BOTH speaker gender AND addressee gender AND relative age**!
  - `[STYLE_OPTION]` Lock honorific strategy at `NEW` (`localize` vs `retain_korean_titles` vs `hybrid` — e.g., keeping `Hyung/Oppa/Sunbae` or mapping directly to Vietnamese `anh/chị/tiền bối` where Vietnamese mirrors Korean almost 1:1!).
  - **`-님` (`nim`) & `-씨` (`ssi`):** `-님` shows high respect (Guildmaster-nim, Constellation-nim); `-씨` is polite-distant (NEVER translates as warm intimacy!).

---

## 5. Murim Hanja Homophones vs Modern Hunter Loanwords (`[HARD]` Genre-Coupled!)

Modern Korean is written almost entirely in **Hangul-only orthography (`한글전용체제`)**, which hides Sino-Korean (*Hanja*) roots behind identical Hangul spellings! This is the single sharpest **`Source (ko) × Genre`** interaction in Korean webnovels:

1. **Murim / Historical (`무협 / 무림 / 사극`) — Hanja Homophone Disambiguation:**
   - Identical Hangul words mean completely different things depending on hidden Hanja:
     - `기` -> `氣` (qi/inner energy) vs `器` (vessel/weapon) vs `旗` (banner/flag) vs `技` (technique).
     - `검기` (`劍氣` sword qi) vs `검강` (`劍罡` sword aura) vs `내공` (`內功` internal energy) vs `진기` (`眞氣` true qi) vs `마교` (`魔教` Demonic Cult) vs `정파 / 사파` (`正派 / 邪派` Orthodox / Unorthodox factions) vs `화산파` (`華山派` Mount Hua Sect) vs `무림맹` (`武林盟` Murim Alliance).
   - **`[STYLE_OPTION]` CRITICAL MURIM ROMANIZATION LOCK (per DBpia Murim research):** For non-CJK targets (`en`, `es`, `ru`, `id`, etc.), lock ONCE at `NEW` whether Korean Murim names/sects use **Korean Revised Romanization** (`Murim`, `Hwasan`, `Cheongmyeong`, `Magyo`) OR **Chinese Pinyin** (`Wulin`, `Huashan`, `Qingming`) OR **Translated English** (`Mount Hua Sect`, `Demonic Cult`). For `vi` / `zh`, verify exact Hanja roots before converting to Sino-Vietnamese (`Hoa Sơn phái`, `Ma Giáo`, `Kiếm Khí`) or Chinese characters! **Mixing Korean RR and Pinyin inside the same novel is a severe consistency defect.**
2. **Hunter / Dungeon / Romance Fantasy (`헌터물 / 로판`) — Loanwords & Konglish:**
   - Modern Hunter/Gate novels use English loanwords in Hangul (`헌터` Hunter, `던전` Dungeon, `게이트` Gate, `각성자` Awakener, `길드` Guild, `레이드` Raid, `스킬` Skill, `마나` Mana, `랭커` Ranker) alongside native Sino-Korean terms (`마석` Mana Stone, `이능력` Ability, `성좌` Constellation, `회귀` Regression).
   - **Romance Fantasy (`로판`):** Western/European pseudo-historical names written in Hangul (`아르테미스`, `카르멘`, `클로드`, `공작` Duke, `후작` Marquess, `백작` Count, `자작` Viscount, `남작` Baron, `영애` Lady, `황태자` Crown Prince). Verify consistent Western spelling once at `W2` — never drift between `Claud`, `Claude`, and `Klaude`!
   - **Konglish False Friends (`[HARD]`):** `컨디션` = physical state/stamina (not general condition); `스펙` = qualifications/stats (not eyeglasses); `멘탈` = mental fortitude (`멘탈이 나가다` = mentally shattered); `파이팅` = "You got this! / Cheer up!" (NOT *"Fighting!"* literally); `스킨십` = physical affection/touch; `원룸` = studio apartment; `핸드폰` = mobile phone; `트라우마` = psychological trauma; `어필하다` = promote oneself / highlight charm; `오버하다` = overreact / go overboard; `눈치` (*nunchi*) = reading the room / social tact (NO single English word — translate contextually!).

---

## 6. Numbers, Units, Currency & Idioms

- **`[HARD]` Sino-Korean Large Numerals (`만 / 억 / 조`):**
  - `1만` (`만` = 萬) = **10,000** (`10만` = `100,000`; `100만` = `1,000,000`).
  - `1억` (`억` = 億) = **100,000,000** (100 million — NEVER `1 billion`! `10억` = `1 billion`!).
  - `1조` (`조` = 兆) = **1,000,000,000,000** (1 trillion).
  - Korean currency: `1억 원` = 100 million won (roughly ~\$70k–\$80k USD — keep `won` with exact numeral, NEVER convert into USD or call `1억 원` "1 billion won"!).
- **Dual Number Systems:** Native Korean (`하나, 둘, 셋` — age, hours, counters) vs Sino-Korean (`일, 이, 삼` — dates, money, floors, minutes, chapters). Note **traditional Korean age** (`만 나이` vs `한국 나이` in pre-2023 novels where characters can be 1–2 years older than Western age — do NOT alter stated numbers!).
- **Units:** `평` (*pyeong* ≈ 3.3 m² for apartments), `리` (*ri* ≈ 393 m in Murim/Joseon — NOT 1 mile!), `척` (*cheok* ≈ 30.3 cm), `관`, `냥` (*nyang* traditional currency).
- **Korean Idioms (`사자성어` & Native Proverbs):** `식은 죽 먹기` (piece of cake), `눈이 높다` (picky / high standards), `발이 넓다` (well-connected), `가슴이 철렁하다` (heart sank), `기가 막히다` (speechless — either amazed OR appalled depending on tone!).

---

## 7. Onomatopoeia (`의성어 / 의태어`) & Mobile Webnovel Rhythm

- Korean has one of the world's richest **vowel-harmony ideophone systems** (bright vowels `ㅏ/ㅗ` = light, quick, small vs dark vowels `ㅓ/ㅜ` = heavy, slow, ominous: `반짝반짝` twinkling vs `번쩍번쩍` flashing intensely; `두근두근` heart fluttering vs `쿵쾅쿵쾅` heart pounding violently; `피식` faint scoff vs `푸흡` stifled burst of laughter; `화르륵` bursting into flame; `우르릉` thunderous rumble; `스윽` sliding smoothly; `흠칫` flinching).
- `[DEFAULT]` Translate the **physical motion, weight, and emotional shade** into vivid target verbs/adverbs rather than literal sound captions (`*flinch*`, `*smirk*`) unless SFX styling is locked.
- **Short 1-Line Dramatic Beats:** Korean webnovels deliberately isolate 1-line cliffhangers, system chimes, and punchlines (`[띠링!]`, `그 순간.`, `죽었다.`). Preserve paragraph pacing — do NOT fuse dramatic solo lines into dense wall-of-text paragraphs!

---

## 8. Source-Specific AI-TL Failure Catalog (`ko -> *`)

| # | Failure Mode | Concrete `ko` Trigger | Typical AI Failure | Correct Shift-Left Handling |
|---|---|---|---|---|
| 1 | **Collapsing Thought `'...'` Into Speech `"..."`** | `'이 녀석, 미쳤나?'` followed by `"네, 알겠습니다."` | Renders both in `"..."`, making the character insult their boss out loud! | `[HARD]` Keep internal monologue strictly distinct (italics or single quotes per target preset) from spoken dialogue. |
| 2 | **Dropping `반말 <-> 존댓말` Shift** | Junior suddenly says `"야, 그만해."` after 40 chapters of `존댓말` | Flat English *"Hey, stop."* with zero recognition of the shockingly abrupt register drop | Signal register breach via sharp diction, dropped title/honorific, or pronoun shift (`vi`: `tôi–anh` -> `tao–mày` / `cậu`). |
| 3 | **Murim Hanja Homophone Misreading** | `화산의 검기가 하늘을 갈랐다.` | Translates `화산` as *"volcano"* instead of **Mount Hua (`華山`)**, or `마교` as *"magic school"*! | `[HARD]` Disambiguate Hangul homophones by genre glossary (`Mount Hua's sword qi` / `kiếm khí Hoa Sơn`). |
| 4 | **`1억` = Billion `10×` Error** | `던전 공략 보상: 3억 원` | *"3 billion won"* | **`300 million won`** (`300 triệu won`). |
| 5 | **Final-Verb Negation Inversion** | Long 3-clause sentence ending in `~라고 볼 수만은 없었다.` | Translates opening clauses affirmatively and loses the hedged final negation | Parse verb-final predicate FIRST; preserve nuanced double-negative (*"could not simply be seen as..."*). |
| 6 | **Konglish Literalism** | `오늘 컨디션이 안 좋아서 멘탈이 나갔다. 파이팅!` | *"Condition is bad so mental went out. Fighting!"* | *"I'm feeling off today and totally lost my composure. Hang in there / You've got this!"* |
| 7 | **Premature Gender Assignment on `그`** | Ambiguous mysterious figure referred to as `그` / `상대` | Forces `he` immediately even though canon reveals a woman 5 chapters later | Check `Cast Gender Block`; preserve gender neutrality when canon withholds it. |
| 8 | **Roman Fantasy Name Drift** | Hangul `카르멘 / 클로드 / 아르젠트` across chapters | Drifts between `Klod / Claude / Claud` | Lock exact Latin spelling on first verified appearance in `MASTER_GLOSSARY.json`. |

- **Counter-Example (`[EXCEPTION]`):** When a Constellation or System intentionally speaks in **clipped, cryptic, bracketed fragments** (`[성좌, '검은 불꽃의 감시자'가 당신의 선택을 흥미롭게 바라봅니다.]`), preserve the stylized system syntax rather than rewriting it as casual human narration!
- **Ambiguous Case:** `기가 막히다` and `어이가 없다` can express either **outrage/disbelief** (*"unbelievable nerve!"*) OR **awe/admiration** (*"breathtakingly good!"*). Always read surrounding emotional cues before picking positive vs negative polarity!

---

## 9. 3D Cross-Dimension Notes & W2–W4 Shift-Left Verification Checklist

- **3D Interactions (`ko × Target × Genre`):**
  - *`ko -> vi` / `ko -> zh`:* Vietnamese and Chinese unlock deep Sino-Korean (`음독` -> Hán–Việt / Hanzi) equivalence for **Murim**, whereas **Hunter/RoFan** must switch to modern loanwords / Western spellings! Vietnamese pronouns (`anh/chị/em/cậu/tôi/ta/ngươi/tiền bối/vãn bối`) map `반말/존댓말/하오체` + `형/오빠/누나/언니` with high precision.
  - *`ko -> ja`:* Near-isomorphic grammar (`SOV`, particles, speech levels), high speed — main traps are false-friend Sino words and over-literal `~의` chains.
  - *`ko -> en/es/ru/fr/de/ar`:* Compensate for lost `반말/존댓말` via T–V pronouns (`tu/vous`, `ты/вы`, `du/Sie`, `tú/usted`) or English cadence/titles; lock **Kontsevich** (`ru`) or **Revised Romanization** (`en/es/fr/de`) for Korean names and decide **Murim RR vs Pinyin vs Translated** at `NEW`.
- **W2–W4 Shift-Left Checklist:**
  - [ ] NFC-normalized Hangul; `0` piracy footers (`무단전재`) or `작가의 말` leaked if stripped; `[상태창]` not misparsed as chapters.
  - [ ] Spoken `"..."` vs internal thought `'...'` boundary preserved 100%.
  - [ ] All Murim Hanja homophones (`화산`, `마교`, `기/검기`, `내공`) verified against genre glossary; `0` mixed RR/Pinyin drift.
  - [ ] All `만 / 억 / 조` magnitudes verified (`1억` = 100 million, NEVER 1 billion).
  - [ ] Speech-level transitions (`반말 <-> 존댓말 <-> 하오체`) and Konglish false friends audited.

Check the scale before rendering `1만` (10,000) or `1억` (100,000,000). Verify the speaker at a change between `반말`, `존댓말` and `하오체`.
