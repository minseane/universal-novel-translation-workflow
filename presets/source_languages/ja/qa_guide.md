# Source Language QA Guide — Japanese (`ja`)

> **Scope:** Japanese Web Novels (WN) and Light Novels (LN) / published fiction from Shōsetsuka ni Narō (小説家になろう / Syosetu), Kakuyomu (カクヨム), Hameln (ハーメルン), Alphapolis, Pixiv, Aozora Bunko, and vertical-layout Japanese EPUBs.
> **Rule Tiers:** `[HARD]` Mandatory invariant · `[DEFAULT]` High-confidence baseline · `[STYLE_OPTION]` Lock once at `NEW` · `[EXCEPTION]` Artistic-intent override.

---

## 1. Raw Platform Ecosystem & Real-World Structural Traps

1. **Platform Fingerprints (`[HARD]` inspect during `NEW` R1 probe):**
   - **Syosetu / Narou (小説家になろう) & Hameln (ハーメルン):**
     - Chapters (`部分` -> renamed `エピソード` in 2024 Syosetu UI) frequently carry separate author prefaces (`前書き` / `<div id="maegaki">`) and afterwords (`あとがき` / `<div id="atogaki">`), bookmark/rating pleas (`ブックマーク・評価よろしくお願いします`), and typo-report thank-yous (`誤字報告ありがとうございます`).
     - **Aozora Bunko markup leakage** from downloaders (`narou2az`, `hameln-downloader`): `［＃改ページ］`, `［＃ここから字下げ］`, `《《傍点》》` (emphasis dots). Strip layout tags cleanly while **preserving the emphasis intent** of `傍点` (e.g., italics or target emphasis) instead of silently dropping it!
     - **WN vs LN Divergence:** Web Novel chapter numbers rarely align 1:1 with published Light Novel volume chapters; lock exact edition provenance in `NOVEL_PROFILE.json`.
   - **Kakuyomu (カクヨム) & Commercial EPUBs (`vertical-rl`):**
     - Commercial Japanese EPUBs use CSS `writing-mode: vertical-rl` (`縦組み`), fullwidth spaces (`\u3000`) at paragraph starts, `tate-chu-yoko` (rotated 2-digit numbers/exclamation marks `!?`), and `―` / `——` (two consecutive horizontal bars) or `……` (two consecutive 3-dot leaders).
     - **Dual-Meaning Ruby / Furigana (`義訓 / 当て字` — `[HARD]` CRITICAL TRAP!):**
       - Formats: Syosetu/Kakuyomu `｜漢字《ルビ》` or `漢字《ルビ》`, HTML `<ruby><rb>怪物</rb><rt>ともだち</rt></ruby>`.
       - **Two totally distinct functions:** (a) *Reading aid* (`｜薔薇《ばら》`, `｜剣聖《けんせい》`) -> use normal reading; (b) **Semantic Twist / Gikun (`｜怪物《ともだち》` = kanji "monster", furigana "friend"; `｜本気《マジ》`; `｜殺す《すくう》` = kanji "kill", furigana "save"; spell names where kanji = meaning and katakana = chanted name!)** -> `[HARD]` NEVER let regex blindly strip ruby before W1/W2 checks! Honor `ruby_policy` (`preserve_dual_warning` / `keep_paren` / `strip_reading_only`) so the hidden second layer is NOT erased! In `｜絶望の一撃《ラスト・ホープ》` the spoken spell can reverse the written meaning. Without a bar, check whether the kana actually give the reading. In `愛読書《こころ》` the brackets may name a book. Preserve the title.
   - **Scene Breaks & Typography:** `＊　＊　＊`, `◇`, `―――`, or 2–3 blank lines mark scene/POV cuts or preface/afterword boundaries; preserve scene breaks reliably so POV jumps do not merge into a single paragraph, and never let a divider near an afterword (`あとがき`) or preface (`前書き`) automatically strip following story prose or plot-bearing notes without checking function.

---

## 2. Encoding, Character Width & False-Heading Guards

- **`[HARD]` Encoding Fallback Priority:** `utf-8-sig` -> `utf-8` -> `cp932` (Windows Shift-JIS extension supporting `①`, `髙`, `﨑`, `〜` better than strict `shift_jis`) -> `euc_jp`. Watch `U+301C` (`〜` Wave Dash) vs `U+FF5E` (`～` Fullwidth Tilde) round-trip quirks in `cp932`.
- **Fullwidth Digits & Alphanumerics:** `第１２話`, `ＬＶ．９９`, `ＨＰ` — normalize digits in heading parsing (`ocr_digit_map`) while respecting target typography rules in body prose.
- **Classic `false_heading_guards`:**
  - Quoted dialogue referencing story arcs (`「プロローグはここで終わりだ」`, `「第3話は明日更新」`).
  - Arc banners (`第一章　王都編` with no body text directly preceding `第1話`).
  - Fullwidth-indented dialogue or letter excerpts (`　――拝啓`).

---

## 3. Pro-Drop Subjects, Speaker Attribution & Narrative Distance

1. **Zero-Pronoun Dialogue Chains (`[HARD]`):** Japanese Light Novels routinely run **10–20 consecutive lines of bare `「...」` dialogue with ZERO dialogue tags** (`〜と言った` omitted!). Speaker identity is encoded via:
   - First-person pronouns (`俺 / 僕 / 私 / あたし / わし / 余`),
   - Sentence-ending particles (`〜だぜ / 〜わよ / 〜ですの / 〜じゃ / 〜っす`),
   - Keigo vs casual verb endings, and turn-taking cadence!
   - `[HARD]` When translating into languages that lack gendered/role-coded sentence endings (`en`, `fr`, `de`, `es`), **track speaker alternation carefully across every line** and insert subtle, natural attribution beats or voice markers ONLY where needed so readers never lose track of who is speaking!
2. **Giving/Receiving Verbs (`あげる / くれる / もらう / 〜てくれる / 〜てもらう`):** These encode **empathy direction (in-group vs out-group)** and **who benefited** — LLMs frequently flip subject and recipient when `くれる` / `もらう` stacks with passive or causative (`〜させられた`).
- Contrast forced 発表させられた with permitted 発表させてもらった. Check beneficiary direction with くれた. Resolve ヒール化 in staged wrestling against healing magic and footwear. Check トランプ, ブービー and 駅弁大学 against names, contest rules and institutional context. 人里 denotes a settlement, 三割引き a 30% discount. Distinguish 魔導/魔道 and Player/Prayer by in-world action.

3. **Adversative Passive (`迷惑の受身`):** `雨に降られた` (*got caught in the rain*, NOT *"was fallen on by rain"*), `隣の人にタバコを吸われた` (*suffered the neighbor smoking*). Preserve the nuance of inconvenience/unwantedness!
4. **Tense Blending (`〜た` vs `〜る` Historical Present):** Japanese narration alternates past `〜た` and vivid present `〜る` freely within a single paragraph (especially in action and internal realization). Unless translating into another aspect-flexible language, maintain the target novel's locked tense without awkward tense ping-pong, preserving vividness via rhythm instead.

---

## 4. `役割語` (Yakuwarigo), Pronouns & `敬語` (Keigo) Hierarchy

Japanese encodes character age, gender, status, archetype, and relationship distance directly into pronouns and verb endings:

| Dimension | Japanese Source Markers | Translation Pitfall | Shift-Left Strategy |
|---|---|---|---|
| **First-person (`一人称`)** | `俺` (rough/confident male), `僕` (polite/youthful male or tomboy), `私` (neutral/formal), `あたし` (casual female), `わし` (elder/master), `余 / 朕` (sovereign/deity), `拙者 / 某` (samurai), `ボクっ娘` (girl using `僕`), calling oneself by own name (childish/cute) | Flattening all of them to identical plain `I` or `tôi` erases character archetype (`役割語`)! | Lock a **Character Voice Profile** in `voice` in Master: carry tone through diction, rhythm, and target-appropriate pronouns (e.g., `vi`: `ta/lão phu/tại hạ/em/tôi`; `en`: cadence/contractions/formality; `ko`: `나/저/짐/이 몸`). |
| **Second-person (`二人称`)** | `あなた` (wife->husband OR cold/distant stranger — **rarely friendly!**), `君` (superior->junior or romantic), `お前` (close friend OR hostile), `てめえ / 貴様` (hostile/archaic), `あんた` (blunt), using **Name + Honorific** instead of `you`! | AI translates `あなた` literally as warm *"you"* when it is actually icy distancing, OR drops a sudden shift from `Name-san` -> `given name without suffix` (`呼び捨て`)! | `[HARD]` Treat **name-calling shifts** (`苗字+さん` -> `下の名前` / `呼び捨て`) as major relationship plot beats! Never miss or blur them! |
| **Honorific Suffixes** | `-san`, `-kun`, `-chan`, `-sama`, `-dono`, `-senpai`, `-sensei`, `-shi` | Mixing retained Japanese suffixes with localized equivalents inconsistently across chapters | `[STYLE_OPTION]` Lock ONE policy at `NEW` (`retain_suffix` vs `localize` vs `adaptive_hybrid`) and enforce 100% across all batches! |
| **Politeness (`敬語 / タメ口`)** | `丁寧語` (`です/ます`), `尊敬語` (exalting), `謙譲語` (humbling), `タメ口` (plain casual), `お嬢様言葉` (`〜ですわ`) | AI drops politeness drops (e.g., a polite servant suddenly slipping into `タメ口` in shock or rage!) | Track speech-level breaks (`敬語崩れ`) as emotional/plot markers in `W4`. |

---

## 5. Proper Nouns, Kanji/Katakana Traps & `和製英語` (*Wasei-Eigo*)

1. **Kanji readings:** Ruby gives a reading, not definitive Latin spelling. Respect changes in gikun by scene, nested quotations and regional voice. Remove only identified platform labels. Preserve 〇〇 where meaningful and distinguish name links, rules and interruptions before changing ―― or ──.
2. **Katakana Fantasy/Foreign Names:** Katakana collapses `L/R`, `B/V`, `F/H`, `S/TH` (`アリス` Alice, `ルシファー` Lucifer, `ヴァルキリー` Valkyrie). Verify established mythological/IP/Western spellings before inventing eccentric spellings (`Rushiifa`!). Never derive Sino-Vietnamese or Pinyin readings from katakana (`[HARD]`).
3. **`和製英語` (*Wasei-Eigo* — Pseudo-English False Friends — `[HARD]`):**
   - `マンション` = **condominium / apartment building** (NOT *"mansion"*!).
   - `スマート` = **slim / sleek / stylish** (NOT *"intelligent"*!).
   - `テンション高い` = **hyped / pumped up / excited** (NOT *"high tension / stressed"*!).
   - `マイペース` = **at one's own pace / unbothered**; `カンニング` = **cheating on a test** (NOT *"cunning"*!); `クレーム` = **customer complaint** (NOT *"claim"*!); `コンセント` = **electrical outlet** (NOT *"consent"*!); `アルバイト` = **part-time job**; `サービス` = **on the house / freebie / fanservice**; `リベンジ` = **rematch / second try** (often sports/exams, NOT bloody revenge!); `ナイーブ` = **sensitive / emotionally fragile** (NOT merely gullible!).
4. **Sino-Japanese False Friends (Critical for `ja -> zh` / `ja -> vi` / `ja -> ko`!):**
   - `勉強` = study (JA) ≠ reluctantly (ZH); `手紙` = letter (JA) ≠ toilet paper (ZH); `娘` = daughter/girl (JA) ≠ mother (ZH); `愛人` = mistress/lover (JA) ≠ spouse (ZH); `丈夫` = sturdy (丈夫な鞄), distinct from 大丈夫 (JA) ≠ husband (ZH); `大方` = mostly (JA) ≠ generous (ZH); `気にする` = worry/mind ≠ angry (`生气`).

---

## 6. Numbers, Traditional Units, School System & Cultural Shorthand

- **`[HARD]` CJK Magnitudes:** `一万` = **10,000**; `一億` = **100,000,000** (NEVER `1 billion`! `十億` = `1 billion`; watch false-positive compounds like `億劫` = troublesome/bothersome, not a number).
- **Japanese Units & Calendar:** `畳` (*tatami mat* area ≈ 1.62 m² — `六畳一間` = small 6-tatami studio), `坪` (*tsubo* ≈ 3.3 m²), `尺` (~30.3 cm), `寸` (~3.03 cm), `里` (check era and setting before using 3.93 km), `両` (Edo gold coin), `円` (yen). `三割` is 30%. `三割引き` takes 30% off.
- **School Year Mapping:** `中1–中3` (7th–9th grade / junior high), `高1–高3` (10th–12th grade / high school; `高校一年` = 1st-year high school = 10th grade, NOT "freshman" unless localized to US style!), `先輩 / 後輩` (*senpai / kōhai*), `部活` (school club activities), `文化祭` (school cultural festival), `修学旅行` (school trip).
- **Seasonal & Cultural Shorthand:** Cherry blossoms = April school start/farewells; cicadas/fireworks/yukata = peak August summer; `お盆` (Obon); `初詣` (New Year shrine visit). Preserve seasonal mood rather than flattening to bare dates.

---

## 7. Onomatopoeia (`擬音語 / 擬態語`), Inner Monologue & Light Novel Pacing

- **Rich Sound & State Ideophones:** Japanese relies heavily on **mimetic words (`擬態語`)** that have NO literal sound — `シーン` (dead silence), `ドキドキ` (pounding heart), `ワクワク` (thrilled anticipation), `ニヤニヤ` (smug grin), `ボロボロ` (battered/ragged), `キラキラ` (sparkling), `ジト目` (deadpan half-lidded stare), `ドン引き` (visibly put off / recoiling in awkwardness).
  - `[DEFAULT]` Render mimetics into vivid target-language verbs, adjectives, and sensory beats — NEVER leave untranslated romaji (`*dokidoki*`, `*shiin*`) unless stylized manga/LN SFX are explicitly locked (`[STYLE_OPTION]`).
- **Function-First Bracket & Pre-Dialogue Conventions:** `「...」` often marks spoken dialogue, `『...』` nested quotes/telepathy/broadcasts/titles/system lines, and `（...）` inner thoughts or `ツッコミ` asides — always check who reads the line, who replies, and whether the scene continues before normalizing quotes or stripping text after a divider (`―――` / `＊`). When a Japanese lead-in clause ends with a trailing comma directly before dialogue (`...で、「……」`), adapt the boundary to natural target-language syntax (e.g., `.`, `:`, or `...` where warranted — do not leave a dangling comma and do not mechanically turn every `で、` into an ellipsis).
- **Comedic `ボケ / ツッコミ` (Straight-Man Timing):** Preserve crisp short paragraph beats and punchline rhythm — do NOT merge rapid-fire 1-line exchanges into bloated literary paragraphs.

---

## 8. Source-Specific AI-TL Failure Catalog (`ja -> *`)

Check the stem before `そうだ`. `降りそうだ` signals appearance, `降るそうだ` reports hearsay. At W2B consult Kotobank or Jisho when needed. Cross-check Pixiv Dic IP clues with official usage.

| # | Failure Mode | Concrete `ja` Trigger | Typical AI Failure | Correct Shift-Left Handling |
|---|---|---|---|---|
| 1 | **Erasing Gikun / Dual-Layer Ruby (`[HARD]`)** | `俺の｜怪物《ともだち》` / `｜本気《マジ》かよ` / forced-reading title wordplay | Outputs only literal kanji OR only furigana, destroying the authorial twist (even when the model knew the wordplay!) | Follow `ruby_policy`: surface both layers cleanly via context, italics, or approved glossing; flag in `W4` if a motif-bearing gikun was flattened. |
| 2 | **Cross-Segment Motif & Subculture Blindness** | Recurring gaze verbs, embedded song titles, J-Rock/anime/ACG allusions acting as subtext | Fluent sentence-level prose that destroys the motif link or translates a real band/song title literally | Log recurring motifs & subculture allusions in `DOMAIN_ERRORS_AND_LORE.md` during `W2`; verify proper-noun status before translating titles literally. |
| 3 | **Double Negatives & Nuanced Scope (`わけではない / ないこともない`)** | `嫌いなわけではない。` / `行かないこともない。` | Flips to *"I like it"* or *"I hate it"* | Keep guarded nuance: *"It's not that I dislike it"* / *"It's not out of the question that I'd go"*. |
| 4 | **`和製英語` Mistranslation** | `古いマンションに住んでいて、今日はテンションが高い。` | *"Lives in an old mansion, tension is high today."* | *"Lives in an old apartment building, feeling super hyped today."* |
| 5 | **Speaker Swap in Tagless Dialogue** | 12 consecutive `「...」` lines with dropped subjects | Silently swaps Character A and Character B halfway down the page | Map every turn against `一人称` / `語尾` / `役割語` before rendering; verify alternation in `W4`. |
| 6 | **Dropping `〜てしまう` (Regret / Completion)** | `約束を忘れてしまった。` | Flat *"I forgot the promise."* (loses regret/accident nuance) | Check whether it marks completion or an unwelcome outcome (*"lỡ quên mất"* here). |
| 7 | **Over-Literal `〜の` Chains & `こと / もの` Nominalizers** | `彼が昨日駅で買った本のことだが…` | Clunky nested *"the thing of the book that he bought..."* | Restructure into idiomatic target syntax (*"About that book he bought at the station yesterday..."*). |
| 8 | **Japanese `里` vs Chinese `里` Error** | `十里先` in historical/fantasy `ja` | Assumes 5 km from modern Chinese *li* | Check the era and setting. Use ~39 km only where the Japanese *ri* is ~3.93 km. |

- **Counter-Example (`[EXCEPTION]`):** If a character speaks intentionally stilted, broken, or overly polite *chuunibyou* (`中二病`) melodrama (`「我が左腕に宿りし漆黒の炎よ……！」`), **preserve the theatrical absurdity** — do NOT modernize it into plain casual speech!
- **Ambiguous Case:** `大丈夫` (*daijōbu*) means either **"I'm fine / it's okay"** OR a polite **"No thank you / I don't need it"** (`袋は大丈夫です` = *"No bag needed, thanks"*). Always check offer-vs-reassurance context so politeness is not flipped to acceptance!

---

## 9. 3D Cross-Dimension Notes & W2–W4 Shift-Left Verification Checklist

- **3D Interactions (`ja × Target × Genre`):**
  - *`ja -> zh` / `ja -> ko`:* Beware Kanji false friends (`手紙`, `勉強`, `娘`, `愛人`, `丈夫`) and `の -> 的 / 의` calque chains; `ja -> ko` aligns cleanly on politeness tiers (`敬語 <-> 존댓말`).
  - *`ja -> vi`:* Vietnamese pronouns capture `役割語` & `敬語` far more expressively than English (`em/anh/cậu/tớ/ta/lão phu/tiểu nhân`); NEVER force Sino-Vietnamese onto Japanese names or modern loanwords.
  - *`ja -> en/es/fr/de/ru`:* Compensate for missing Japanese sentence-final particles through dialogue cadence, contractions, and locked honorific policy (`Hepburn` for Latin, `Polivanov` for `ru`).
- **W2–W4 Shift-Left Checklist:**
  - [ ] All ruby/furigana instances audited — `0` semantic `義訓/当て字` twists silently stripped; `傍点` emphasis preserved.
  - [ ] `前書き / あとがき` and Syosetu/Kakuyomu bookmark pleas handled cleanly per `author_note_policy`; `0` Aozora `［＃...］` tags leaked.
  - [ ] Tagless `「...」` dialogue chains audited turn-by-turn for speaker & gender continuity.
  - [ ] `和製英語` (*wasei-eigo*), Kanji false friends, `大丈夫` refusals, and `わけではない` nuances checked.
  - [ ] Honorific suffix policy & `呼び捨て` name-shift milestones verified consistent across all chapters.
