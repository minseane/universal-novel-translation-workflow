# Source Language QA Guide — Chinese (`zh`)

> **Scope:** Simplified (`zh-Hans`) and Traditional (`zh-Hant`) Chinese webnovels and published fiction from Qidian, Fanqie, JJWXC, Zongheng, Faloo, 69shuba, biquge-derived crawls, and EPUB/TXT exports.
> **Rule Tiers:** `[HARD]` Mandatory invariant · `[DEFAULT]` High-confidence baseline · `[STYLE_OPTION]` Lock once at `NEW` · `[EXCEPTION]` Artistic-intent override.

---

## 1. Raw Platform Ecosystem & Real-World Scraping Traps
- 差点 indicates a near miss. Test 差点没 against the actual outcome and speaker's hopes. 两头巨怪 counts two creatures, 双头 describes two heads. 张三等四人 includes the named person in four. 亿点点 exaggerates, 三亿 counts.
- Test ordinary meaning against intent. Never assume every occurrence is internet slang or a meme. 中二 may tease or parody, 贤者时间 can imply intimacy (distinct from a literal sage), 社死 may exaggerate embarrassment, 闷骚 denotes outwardly reserved yet inwardly bold (distinct from 傲娇, outwardly prickly yet inwardly fond), and 当托 involves a shill. Render 子弹时间 as the slow-motion "bullet time" effect rather than literal bullet-clock time. Check physical action before treating 三板斧 or 降维打击 as figurative, and literal context before reading 碰瓷 as a staged-accident scam or 肥羊 as an easy mark rather than a fat sheep. Check context before reading 出生 (birth) as a jab at 畜生, 豹 (leopard) or 诗人 (poet) as sound play, or 拉矢 and 翔 as toilet humor. 翔 can also mean soaring or be part of a name. Preserve the image in 光阴岁月长河 without stacking synonyms.


1. **Platform Fingerprints (`[HARD]` inspect during `NEW` R1 probe):**
   - **Qidian (起点) / Zongheng (纵横) / Faloo (飞卢):** Frequent `二合一` / `大章` (merged 2-in-1 chapters of 4k–12k CJK), VIP anti-theft placeholder chapters (`防盗章` — duplicate/nonsense text meant to be refreshed later!), `求月票 / 求追读 / 感谢盟主打赏` author tails, and chapter-level `本章说` comment artifacts in scraped exports.
   - **Fanqie (番茄小说):** Heavy use of **custom webfont / Private Use Area (PUA `U+E000..U+F8FF`) character obfuscation** in scraped raw files! `[HARD]` If `probe-source` detects PUA characters above threshold, **STOP immediately** — never feed undecoded PUA glyphs into translation (they corrupt proper nouns and numbers silently). Also watch `番外 / 特别篇 / if线` special chapters.
   - **JJWXC (晋江文学城):** Author notes (`作者有话说` / `作话`) often carry plot-critical worldbuilding, historical footnotes, or joke dialogue; `[STYLE_OPTION]` lock `author_note_policy` (`preserve` vs `strip`) at `NEW` rather than blindly deleting! Also watch `防盗比例` anti-piracy replacement chapters where an unrelated prose block substitutes for the real chapter.
   - **Aggregator / Scraper Mirrors (`biquge`, `69shuba`, pirated TXT crawlers):**
     - **Mixed/scrambled chapter ordering** (e.g., documented `69shuba` chapter-body confusion bugs): always run sequential heading & continuity spot-checks at `W1`.
     - **Glued headings** lacking a preceding newline (`...结束了。第142章 暗潮`), **duplicate consecutive chapters** with identical or slightly OCR-corrupted bodies, and **mid-paragraph watermark ads** (`请记住本书首发域名`, `天才一秒记住本站地址`, `手机用户请浏览`, `本章未完，请点击下一页继续阅读`).
2. **Censorship Euphemisms & Self-Censored Glyphs (`河蟹` / `和谐` — `[HARD]`):**
   - Raw Chinese webnovels frequently mask sensitive words (violence, anatomy, politics, profanity) via `**`, `口口`, `和谐`, pinyin initials (`tmd`, `cnm`, `nmsl`, `sh`), homophones (`河蟹` for 和谐, `卧槽/我擦` for profanity, `草` for 操, `死了` replaced by `嘎了`/`领盒饭`), or split radicals (`木仓` for `枪`, `死` -> `夕匕`).
   - `[DEFAULT]` Decode the author's intended meaning in context without adding gratuitous explicitness or translator footnotes — never decode a single-char/homophone substitute when it is a literal noun or part of a surname/place name; `[EXCEPTION]` if `**` / `[已屏蔽]` is an **in-universe system/forum censor joke**, preserve the censorship marker deliberately!

---

## 2. Encoding, OCR & False-Heading Guards

- **`[HARD]` Encoding Fallback Priority:** `utf-8-sig` -> `utf-8` -> `gb18030` (strict superset of `gbk`/`gb2312`) -> `big5` (Traditional Taiwan/HK raws). Verify `0` `U+FFFD` replacement characters before accepting `SOURCE_CLEAN`.
- **OCR Digit & Punctuation Corruption:** Scanned/OCR sources turn `0` into `口` or `〇`, `1` into `l/I`, `—` into `-`, or drop closing quotes. Normalize only structural chapter headers/markers during W1 cleaning — NEVER silently rewrite ambiguous story prose without logging an editorial exception.
- Even after clean decoding, inspect possible inserted watermarks “[零一二三四五六七八九十百千万]{2,5}” and stray ASCII question marks (?<=[一-鿿])\?(?=[一-鿿]). Check 景553元, 游-戏, missing units or symbols (4 16秒, lost @), damaged emoticons, split names and trailing noise in context. Keep genuine questions, codes and memes such as 648 or 233.
- **Classic `false_heading_guards`:**
  - Quoted dialogue starting with a chapter string: `“第一百二十章里写得清清楚楚……”` (must NOT split chapter!).
  - Ordinary narrative ordinals matching `第X回/节/章`: `第三节车厢` (carriage #3), `第一回见面` (the first time meeting), `第一章的笔记`.
  - Volume headers (`第一卷 沧海桑田`) stacked right above `第一章` — keep volume headers attached as metadata or sub-banners, never as empty `TITLE_ONLY` chapters.

---

## 3. Grammar, Pro-Drop Subjects, Tense & POV Shifts

1. **Pervasive Pro-Drop (`[HARD]`):** Chinese routinely omits grammatical subjects and objects across 3–6 clauses once a topic is established. Never blindly assign omitted subjects to the most recently mentioned noun; trace the active agent chain across the full paragraph (`prev_scene` + current scene).
2. **Action Direction & Agent/Material Markers (`把 / 被 / 给 / 由 / 用 / 以`):**
   - `由 A 用 B 制作` = made **by A** **using B** — LLMs frequently swap agent `A` and material `B` in long nested modifiers!
   - Check the reply before interpreting rhetorical negatives (`难道不… / 岂不是… / 哪有不…`). In `A 和/与/跟 B`, distinguish joint actors from a participant acting with or toward another. Narrative `你` can be generic.
   - `A 被 B 抢走了 C` = A had C stolen by B (malefactive passive); avoid clunky literal passives in target languages where active voice is natural, while preserving who suffered the loss.
3. **Tenseless Verbs & Aspect Particles (`了 / 着 / 过 / 在 / 将`):**
   - Chinese marks aspect rather than morphological tense. When translating into tense-marked target languages (`en`, `es`, `pt`, `fr`, `de`, `ru`, `it`, `ja`, `ko`, `ar`, `tr`, `hi`), lock the baseline narrative tense (`past` vs `present`) once at `NEW` and track flashback/future markers (`曾经`, `当年`, `早晚`, `即将`) explicitly so tense does not drift mid-scene.
4. **Free Indirect Discourse & POV Shifts:** Chinese webnovels frequently pivot from 3rd-person omniscient narration straight into unmarked character interiority (`他心想` omitted). Check punctuation (`……`, `？`, `！`), modal particles (`罢了`, `倒也是`, `呵`), and register shifts before flattening interior monologue into dry narration.

---

## 4. Pronouns, Honorifics, Gender Ambiguity & Hierarchy

- **Flat Spoken `tā` vs Written `他 / 她 / 它 / 祂` (`[HARD]`):**
  - The written distinction `他` (he) vs `她` (she) is modern (1920s) and inconsistently applied in fast-serialized webnovels; `他` often appears as gender-neutral or as an author typo for female characters, while `祂` specifically marks **deities / cosmic entities / revered divine beings**!
  - `[HARD]` Record confirmed gender cues in the Master and directed address in `CAST_RELATIONS.json`. Preserve intentional ambiguity. Temperament and genre cannot establish gender.
  - `[HARD]` Preserve **`祂`** as an elevated divine pronoun/honorific in target languages that support it (e.g., `Ngài` in `vi`, capitalized `He/It/They` or elevated register in `en`/`ru`/`ar`/`es`), unless the speaker is deliberately blaspheming (`[EXCEPTION]`). Compare narration against direct address and status before/after a role shift: respectful address for rank does not establish divinity, later titles must not be pulled backward, and ironic or locked choices stand.
- **Flat `我 / 你 / 您` into High-Pronoun Targets (`vi`, `ja`, `ko`, `th`, `id`, `ru`, `fr`, `de`, `es`, `ar`, `hi`):**
  - Chinese `你` hides massive social distance, kinship, sect seniority, and court rank; the shift from `您` to `你` (or vice versa) can mark a relationship change. Check whether the speaker is simply being courteous. Track directed pairs (`A -> B` ≠ `B -> A`) and shift triggers in `CAST_RELATIONS.json`.
- **Relational Titles & Kinship Traps:**
  - `师兄 / 师姐 / 师弟 / 师妹` follow **order of entry into the sect**, NOT biological age!
  - `哥 / 姐` frequently function as social/workplace/romantic/fandom honorifics, not biological siblings.
  - `老师` in entertainment/creative industries is a respectful peer title, not "schoolteacher".
  - `公公` = father-in-law (household) vs court eunuch (palace); `妈妈` = mother (modern) vs senior female steward/wet nurse (`嬷嬷`, ancient household).

---

## 5. Proper Nouns, Polysemy (`Branch A/B/C`) & Longest-Match Compounds

- **Never Guess Readings From Pinyin Alone:** Multi-reading surnames and characters (`单 Shàn`, `解 Xiè`, `查 Zhā`, `区 Ōu`, `曾 Zēng`, `乐 Yuè`, `仇 Qiú`, `朴 Piáo`, `重 Zhòng/Chóng`, `长 Cháng/Zhǎng`, `朝 Cháo/Zhāo`) affect Pinyin, Sino-Vietnamese, Sino-Korean, and Palladius transliteration alike. Verify by Hanzi + surname usage!
- **Foreign Names in Hanzi Transcription:** Distinguish native Chinese names from phonetic transcriptions of Western/Japanese/Korean/IP names (`亚瑟`, `艾尔`, `克苏鲁`, `莎士比亚`). Apply `proper_noun_strategy_by_source.zh` in the target preset (`pinyin`, `sino_vietnamese`, `palladius`, `teochew/pinyin-thai`, `revised_romanization`/`hanja`, etc.) without forcing Chinese-style romanization onto clearly Western/IP names! For a familiar `小X / 阿X / 老X` referring to a known foreign name, keep the nickname tied to its locked stem and tone instead of retranscribing the isolated syllable.
- Check what `者 / 人 / 组` denotes. An agent may be nonhuman. A sentient `骨人` differs from inert bones. `列车组` can mean the crew rather than the train, while `电池组` is a battery pack.
- **3-Branch Polysemy Discipline & Short-Name Boundary Check (`[HARD]`):**
  - Before accepting a short span as a proper noun, test reading `name + next character` and the whole phrase as an ordinary expression; check grammatical role and who is addressed before looking up the root. If only one sense occurs, do not invent a second; never turn this reading check into regex.
  - `Branch A` (unambiguous locked terms in scope): apply **longest-match first** so short components (`书院`, `清风`) never fracture longer compounds (`青松书院`, `清风明月剑`); verify context rather than overriding clear ordinary uses.
  - `Branch B` & `Branch C` (attested competing senses — classified and stored per `W2_TERMINOLOGY.md`): do not default to `Branch C` solely because a form is short, slang, or a nickname. Record each attested sense in `senses[]` and distinguishing cues in `usage_note` (e.g., `深渊`, `虚空`, `影`, `公子`, or a player handle colliding with an ordinary noun) so literal uses stay ordinary and names apply only when referring to the entity.
- **Traditional vs Simplified Conversion Traps:** Never run blind `zh-Hant <-> zh-Hans` character conversion on raw text — one-to-many merges (`发 -> 發/髮`, `后 -> 後/后`, `干 -> 乾/幹/干`, `面 -> 麵/面`, `里 -> 裡/里`, `钟 -> 鐘/鍾`) corrupt proper names and historical titles!

---

## 6. Numerals, Units, Currency, Idioms & Internet Memes

- For `倍`, distinguish the final multiple from the increment. Starting at 10, `增至三倍` yields 30 and `增加了三倍` yields 40. Keep exchange rates (`1点兑4元`, four yuan per point) distinct from decimals (`1.4元`).
- Read `萬一` in a conditional as “in case”, `一成不变` as “unchanging” and `数万人` as an estimate of tens of thousands.
- `两个字/四个字` counts written characters. Preserve the joke and any significant count without forcing the target syllable count. Otherwise “those words” may suffice.

- **`[HARD]` Magnitude Trap (`10×` Fatal Error):**
  - `一万 / 萬` = **10,000** (`10^4`). `W / w` in modern Chinese web slang (`3.5W`, `10w`) = **`万` = 10,000** (NOT thousand `K`!).
  - `一亿 / 億` = **100,000,000** (`10^8` — one hundred million). **NEVER translate `一亿` as `1 billion / 1 tỷ / 1 miliar / 1 миллиард / 1 milliard / 1 Milliarde / 1 مليار / 1 अरब`!** `十亿` = `1 billion` (`10^9`).
- **Fractions & Approximations:** `一成 / 三成 / 九成 / 九成九` = `10% / 30% / 90% / 99%` when quantitative; `小半` = **less than half** (NOT more than half!); `大半` = **more than half / most of**.
- When context supports colloquial omission of the next place value, read `九千八 / 一万二 / 两千五` as 9,800 / 12,000 / 2,500.
- **Time & Traditional Units:** Check period and setting before converting. `一个小时` = `1 hour`, whereas `一个时辰` = **`2 hours`** (`12时辰 = 24h`); `一刻` is often `15 minutes`; `三更` = the 3rd night watch (`23:00–01:00`, NOT `3 AM`!); `一斤` = `500g` in modern mainland China, often `16两` in classical settings (`半斤八两` = six of one, half a dozen of the other); modern `一里` ≈ `500m` (Chinese *li*, NOT English mile `1.6km`!); `石` (`dàn`) = grain/salary volume unit (not "stone/rock"); `码` = colloquial driving speed (`km/h`) vs yard vs `起码` (at least).
- **Four-Character Idioms (`成语`) & Internet Memes (`玩梗`):** Check the event and reply before reading polite praise as 阴阳怪气. A flat delivery can carry the joke. For 成语, 玩梗 or 谐音梗, identify the allusion or sound. Preserve an image if a later line, motif or clue depends on it. Never explain the joke inside the prose. Read the full expression. 老司机 can refer to a driver or an old hand. 老SP may tease someone for being lecherous. Neither label proves age. A bare SP in a stat panel needs its own context. Do NOT insert `(Translator's note: this is a Chinese pun...)` into body prose (`[HARD]`).

---

## 7. Onomatopoeia, Dialogue Rhythm & Punctuation

- **Chinese Sound Words (`拟声词`):** `咚咚`, `哗啦`, `咔嚓`, `啪`, `嗡`, `嗖`, `噗嗤` — render with natural target-language sound verbs or idiomatic SFX rather than raw Pinyin or awkward repetition.
- **Dialogue & Function-First Delimiters:** Mainland uses `“...”` with nested `‘...’`; Taiwan/HK uses `「...」` with nested `『...』`. Before normalizing quotes, `【...】`, or `《...》`, check who can read the line, who replies, and whether the scene continues: normalize only genuine spoken dialogue per the novel's lock, keep channel/emphasis/scene boundaries intact, and do not turn non-system `【...】` (notebooks, inscriptions, forum titles, ironic emphasis, or author notes) into game UI. Punctuation alerts locate passages to inspect, never permission to delete. Preserve deliberately open asides such as `（笑` and `（悲` without leaving empty brackets.
- **Sentence-Final Modal Particles (`啊 / 呢 / 吧 / 嘛 / 呀 / 哟 / 呗 / 呵`):** Carry crucial emotional nuance (coaxing, exasperation, resignation, sarcasm, mild threat). Never drop them wholesale into robotic flat statements, and never render them with the same mechanical tag every time.

---

## 8. Source-Specific AI-TL Failure Catalog (`zh -> *`)

| # | Failure Mode | Concrete `zh` Trigger | Typical AI Failure | Correct Shift-Left Handling |
|---|---|---|---|---|
| 1 | **Polarity Flip on `差点没`** | `他差点没摔下悬崖。` vs `他差点没赶上火车。` | Reverses whether the event happened | Unwanted event (`摔下`): *"almost fell (did not fall)"*; Desired event (`赶上`): *"almost missed (barely caught it)"*. |
| 2 | **`不是…而是…` Collapse** | `这并非善意，而是试探。` | Renders as *"not only... but also..."* | Keep strict contrast: *"not goodwill, but a test"*. |
| 3 | **`亿 / W` 10× Error** | `三亿金币` / `5W人` | *"3 billion gold"* / *"5,000 people"* | **`300 million gold`** / **`50,000 people`**. |
| 4 | **Hedge / Uncertainty Erasure** | `据传 / 或许 / 未必 / 似乎` | Turns speculation into narrator fact (documented Danmei-EPV & detective hazard) | Preserve exact epistemic degree (`reportedly`, `perhaps`, `not necessarily`, `seemed`). |
| 5 | **Gender Stereotyping on `他`** | Early chapter with ambiguous/neutral `他` | Assigns `he` to assertive characters, `she` to gentle ones | Consult confirmed cast cues; keep deliberately ambiguous phrasing until canon reveals. |
| 6 | **Literal Idiom / Meme Calque** | `画蛇添足`, `破防`, `吃独食`, `楼主`, `卧槽`, `草` | Translates `草` as *"grass"*, `楼主` as *"building owner"*, `破防` as *"broke defense"* in chat | Translate pragmatic meaning per scene register (`[EXCEPTION]`: keep combat meaning of `破防` in battle logs, and never blindly decode single-char/homophone censor substitutes like `草` when they appear as literal nouns or inside surnames/place names!). |
| 7 | **Ordinal Scope Mismatch** | `第一百颗宝石的献祭仪式` | *"The 100th sacrifice ceremony of gems"* | *"The sacrifice ceremony for the 100th gem"*. |
| 8 | **Degradation / Repetition Loop** | Long 6k–12k CJK chapters (`二合一`) | Truncates tail or enters `>= 3×` sentence loop | Split mega-chapters (`> 7,500` CJK) at scene/paragraph boundaries; run source-aware repetition & ratio gates. |

- **Counter-Example (`[EXCEPTION]`):** When a Chinese author deliberately writes **ritual chants, stuttering panic, or comedic echo repetition** (`“不！不！不！”`), do NOT let anti-repetition heuristics delete intentional source repetition.
- **Ambiguous Case:** `好不容易` (literally "good not easy") means **"with great difficulty"** (same as `好容易`!) — double-check context whenever `好(不)容易` appears so positive/negative effort is not inverted.

---

## 9. 3D Cross-Dimension Notes & W2–W4 Shift-Left Verification Checklist

- **3D Interactions (`zh × Target × Genre`):**
  - *Sino-sphere targets (`vi`, `ko`, `ja`):* High lexical overlap creates **false-friend traps** (`方便`, `对象`, `手紙`, `勉強`, `娘`, `便宜`), while historical/xianxia genres leverage Sino-Vietnamese / Sino-Korean (`음독`) registers that Western targets must localize or hybridize with Pinyin.
  - *Inflected / gendered targets (`ru`, `es`, `pt`, `fr`, `de`, `ar`, `it`, `hi`; inflected-only `tr`):* Check agreement early. Record gender only when supported. Preserve intended ambiguity. Maintain target-language verb/case agreement (`Palladius` + declension in `ru`, gendered 2nd/3rd person in `ar`/`hi`).
- **W2–W4 Shift-Left Checklist:**
  - [ ] `0` undecoded PUA glyphs (`U+E000..U+F8FF`), `0` `U+FFFD`, `0` `防盗章` placeholder chapters, `0` leaked scraper watermarks.
  - [ ] All `二合一` chapters verified; mega-chapters split cleanly at scene/paragraph boundaries.
  - [ ] All `万 / 亿 / W / 成 / 时辰 / 更 / 石` magnitudes audited (`0` `10×` errors).
  - [ ] `Branch B/C` polysemous terms separated from locked `Branch A` compounds (`longest-match first`).
  - [ ] `祂` vs `他/她/它` verified against confirmed cast cues and deity list; `差点没` / `不是…而是` / hedging intact.
