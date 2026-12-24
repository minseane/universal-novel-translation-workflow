# Target Language Style Guide — Chinese (`zh`)

> **Authorities:** GB/T 15834-2011 (PRC Punctuation Usage), Taiwan MOE Punctuation Standards (`重訂標點符號手冊`), AUSIT Chinese Community Translation Style Guide, and Unicode CLDR `zh`/`zh-Hant`.
> **Rule Tiers:** `[HARD]` Mandatory invariant · `[DEFAULT]` High-confidence baseline · `[STYLE_OPTION]` Lock once at `NEW` · `[EXCEPTION]` Artistic-intent override.

---

## 1. Script & Regional Variant Lock (`[STYLE_OPTION]`)

Lock ONE Chinese script + regional lexical register at `NEW` — **NEVER run naive character-only Traditional/Simplified conversion** because vocabulary and punctuation diverge sharply:
- **`zh-Hans` (Mainland Simplified):** Quotes `“...”` (nested `‘...’`), book titles `《...》`, regional lexicon (`软件`, `激光`, `视频`, `土豆`, `地铁`, `出租车`).
- **`zh-Hant` (Taiwan / HK Traditional):** Quotes `「...」` (nested `『...』`), book titles `《...》`, regional lexicon (`軟體`, `雷射`, `影片`, `馬鈴薯`, `捷運`, `計程車`).
- `[HARD]` Guard one-to-many character splits if adapting across scripts (`发 -> 發/髮`, `后 -> 後/后`, `干 -> 乾/幹/干`, `里 -> 裡/里`, `面 -> 麵/面`, `钟 -> 鐘/鍾`).

---

## 2. Fullwidth Punctuation & Dialogue Typography (`[HARD]`)

- **Standard Fullwidth Marks:** Use fullwidth `，。？！：；（）【】《》` consistently — never mix ASCII `, . ? ! ()` inside Chinese prose (`[EXCEPTION]`: inline code, RPG stats `HP: 100/100`, or decimal numbers `3.14`).
- **Two-Character Ellipsis & Dash:** Standard Chinese ellipsis is **two 3-dot glyphs (`……`)** (`6` dots); standard dash is **two em-dashes (`——`)** (`GB/T 15834`). Never let halfwidth `...` or single `-` replace them!
- **Enumeration Comma (`、`):** Use `、` (顿号) for parallel noun/phrase lists (`剑、枪、戟`), reserving `，` for clause breaks.
- **No Inter-Word Spaces:** Do not insert arbitrary ASCII spaces around every CJK character or between Chinese text and punctuation (optional thin spacing around embedded Latin acronyms is a `[STYLE_OPTION]` locked once).

---

## 3. Pronouns, Formality & Anti-Translationese (`去翻译腔`)

- **`[HARD]` Four-Way Third-Person Precision (`他 / 她 / 它 / 祂`):**
  - `他` (male or mixed/unspecified group `他们`), `她` (female), `它` (inanimate/animal/non-human monster), **`祂`** (deity/divine being in fantasy/mythology). Never collapse `她`/`祂` into `他` by carelessness!
- **Register & Addressing (`你 / 您 / 汝 / 阁下 / 在下`):**
  - Contemporary fiction: `你` (neutral/close) vs `您` (respectful elder/client/superior); avoid stiff archaic pronouns in modern settings.
  - Historical / Fantasy / Light Novel noble register: match social status (`阁下`, `大人`, `殿下`, `前辈`, `在下`, `本座`) consistently per pair.
- **`[DEFAULT]` Eliminating "Translationese" (`翻译腔` — Major AI Failure Mode!):**
  - **Break stacked `的` chains:** English/Japanese pre-nominal modifiers produce suffocating `……的……的……的` chains — split into flowing Chinese paratactic short clauses (`流水句` / `意合`)!
  - **Kill unnecessary `被` passives & `进行 + V` nominalizations:** Chinese uses `被` primarily for **unwanted/adversative** events; use active voice, topic-comment (`门已经锁好了`, NOT `门已经被锁好了`), or `由 / 让 / 受到` instead of mechanical `被` everywhere!
  - **Drop redundant personal pronouns & `一个` (`a/an`):** English *"He put his hand in his pocket and took out a key"* -> natural Chinese **`他把手插进口袋，掏出钥匙`** (NOT `他把他的手放进他的口袋里，拿出了一个钥匙`!).
  - **Kill stiff Europeanized fillers:** Avoid `哦，我的上帝` (*Oh my God* -> `天哪 / 我的天`), `见鬼` overuse, `以一种……的方式` (*in a ... way*), `使得……成为可能`, `做出决定` (-> `决定`).

---

## 4. Transliteration & Numeric Conversion Into Chinese

- **Proper Nouns by Source:**
  - `en`: Follow Xinhua standard phonetic transliteration (`亚瑟`, `艾琳`, `克苏鲁`) for fiction prose; keep official game/brand/IP names (`HP`, `MP`, `Boss`, `NPC` common in webnovels). Lock once in `MASTER_GLOSSARY.json` (never drift `艾伦` vs `阿伦`!).
  - `ja`: Retain exact Japanese Kanji names (`田中`, `藤原`) — convert variant Shinjitai/Kyūjitai per script variant; transliterate Kana-only names (`アリス -> 爱丽丝`, `ユキ -> 雪 / 由纪` verified by source!).
  - `ko`: **Verify genuine Hanja roots first** for Korean names and Murim terms (`김서진 -> 金瑞镇`, `화산파 -> 华山派`) rather than guessing random homophone Hanzi! For Western RoFan names written in Hangul, transliterate directly from the intended Western name (`클로드 -> 克劳德`).
- **`[HARD]` Numbers:** Convert English `1 billion` (`10^9`) accurately to **`十亿`** (NEVER `一亿`!), `1 million` = **`一百万`**, `10,000` = **`一万`**; keep Chinese `万 / 亿` groupings idiomatic (`150,000` -> `十五万`).

---

## 5. Chinese AI-TL Failure Catalog (`* -> zh`)

| # | Failure Mode | Source Trigger | Bad AI Output (`翻译腔`) | Natural Literary `zh` |
|---|---|---|---|---|
| 1 | **Redundant Pronouns + `一个` + `的` Chain** | `en`: *"He lowered his eyes and stared at the cold sword in his trembling hand."* | *"他低下了他的眼睛，盯着在他颤抖着的手里的那把冰冷的剑。"* | *"他垂下眼帘，盯着颤抖掌中那柄冰冷的长剑。"* |
| 2 | **Unnatural `被` Passive** | `en`: *"The letter was written by the princess."* | *"这封信被公主写了。"* | *"这封信是公主亲笔写的。"* |
| 3 | **Japanese Kanji False Friend (`ja -> zh`)** | `ja`: `机の上に娘からの手紙が置いてあった。` | *"桌子上放着来自母亲的手纸。"* (Catastrophic!) | *"桌上放着女儿寄来的信。"* |
| 4 | **`1 billion -> 一亿` (`10×` Error)** | `en`: *"A bounty of two billion credits."* | *"两亿信用点的赏金。"* | *"二十亿信用点的赏金。"* |
| 5 | **Japanese Calque `的说 / 哟` Overuse** | `ja`: `本当にすごいよ！` | *"真是厉害的说！"* (Cringe otaku-calque unless character actually has a quirky verbal tic!) | *"真是太厉害了！"* |

- **Counter-Example (`[EXCEPTION]`):** If a Japanese or English character **deliberately speaks with an eccentric catchphrase** (`〜なのだ`, `〜ですわ`, aristocratic affectation, or comic translationese parody), preserve that signature verbal tic intentionally rather than normalizing it away!
- **Ambiguous Case:** English `"you"` in a tense confrontation — choose `你` (hostile/peer), `您` (sarcastic or polite deference), or `阁下` (fantasy noble) strictly from scene dynamics, never defaulting mechanically to `您`.

---

## 6. Source-Specific Pitfalls (`Source × zh × Genre`)

- **From `en`:** Dismantle nested relative clauses into flowing short clauses; strip redundant `他的/她的/一个/被`; convert `billion -> 十亿`; adapt English swear words and understatement idiomatically (`天哪`, `该死`, `见鬼` varied by character, not canned dubbing clichés!).
- **From `ja`:** Guard EVERY Sino-Japanese false friend (`手紙` = 信, `勉強` = 学习, `娘` = 女儿, `愛人` = 情人, `丈夫` = 结实/没事, `大方` = 大致, `怪我` = 受伤, `人参` = 胡萝卜!); preserve dual-meaning ruby (`｜怪物《ともだち》` using brackets or natural phrasing without erasing the pun); convert Japanese `里` (~3.93 km) carefully so Chinese readers don't mistake it for 500m Chinese `里`!
- **From `ko`:** Verify Hanja roots before writing Chinese characters for Korean personal names and Murim sects/skills (`화산 -> 华山`, `마교 -> 魔教`, `검기 -> 剑气`); avoid stiff Korean particle calques (`~的` overuse for `~의`); render `반말/존댓말` shifts clearly via `你/您`, titles, and modal particles (`啊/呢/吧/哼`).
- **From `zh` (Intra-script Adaptation `zh-Hans <-> zh-Hant`):** Map regional vocabulary and one-to-many character splits cleanly; never run blind character substitution.

---

## 7. Target Verification Checklist (`W4`)

- [ ] `zh-Hans` vs `zh-Hant` script, quote style (`“”` vs `「」`), and regional lexicon 100% consistent.
- [ ] Fullwidth punctuation (`……`, `——`, `、` lists) clean; `0` ASCII punctuation leaks in prose.
- [ ] `0` `翻译腔` markers (excessive `的` chains, redundant `他的/一个`, unnatural `被` passives, canned *"哦我的上帝"*).
- [ ] `0` Japanese Kanji false friends (`手紙/勉強/娘/怪我/人参`) and `0` `billion -> 一亿` `10×` errors.
- [ ] `他 / 她 / 它 / 祂` accurate against `Cast Gender Block` and divine entity list.

## Pair-specific examples for setup, terminology and translation

  - **`zh -> vi`:** Check `他/她/它/祂` (`祂 -> Ngài`), directed pair-wise pronoun dynamics (`CAST_RELATIONS.json`), Sino-Vietnamese vs contemporary native Vietnamese balance by genre, `亿 -> trăm triệu` (never `tỷ`), and platform traps (Fanqie PUA `U+E000..U+F8FF`, JJWXC `作话`, Qidian `二合一`, 69shuba heading quirks).
   - **`ko -> zh`:** Verify exact Hanja roots before locking Murim names/sects/skills (`화산파 -> 华山派`, `검기 -> 剑气`, `마교 -> 魔教`), transliterate RoFan Western names consistently (`클로드 -> 克劳德`), and capture `존댓말 -> 반말` or `하오체` shifts.
  - **`ko -> zh`:** Read clause-final negation/modality (`~지 않았다`, `~할 뻔했다`) before rendering, separate `'...'` thoughts from `"..."` dialogue, and keep `翻译腔` out of Chinese prose.
   - **`ko -> zh`:** Read clause-final negation and modality (`~지 않았다`, `~할 뻔했다`) before translating long pre-nominal modifiers; avoid stiff `翻译腔` (`的` chains, redundant `他的/一个`, unnatural `被` passives).
