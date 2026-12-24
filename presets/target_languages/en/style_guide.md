# Target Language Style Guide — English (`en`)

> **Authorities:** *Chicago Manual of Style* (18th ed. for `en-US` fiction), *New Hart's Rules* (for `en-GB`), Unicode CLDR `en` delimiters, and WMT/MQM literary AI-TL benchmarks.
> **Rule Tiers:** `[HARD]` Mandatory invariant · `[DEFAULT]` High-confidence baseline · `[STYLE_OPTION]` Lock once at `NEW` · `[EXCEPTION]` Artistic-intent override.

---

## 1. Regional Variant Lock (`[STYLE_OPTION]`)

Lock ONE English regional variant at `NEW` (`en-US` default for global webnovels; `en-GB` for British-toned fantasy/mystery) and hold spelling, punctuation, and lexicon 100% consistent:
- **`en-US`:** Double quotes `"..."` with nested `'...'`; periods and commas go **inside** closing quotation marks (`"Wait," he said.`); closed em-dash (`word—word`); `-ize / -or / -er` (`realize`, `color`, `center`, `armor`, `gray`).
- **`en-GB`:** Single quotes `'...'` (or `"..."` in webnovel convention) with logical punctuation (`'Wait', he said.` when quoting fragments); spaced en-dash (`word – word`) or closed em-dash; `-ise / -our / -re` (`realise`, `colour`, `centre`, `armour`, `grey`).

---

## 2. Dialogue, Interior Monologue & Typography

- **`[DEFAULT]` Speech vs Thought vs System Separation:**
  - Spoken dialogue: `"..."` (`“...”`), new paragraph per speaker change.
  - Unspoken internal thought: *italics* (or unquoted free indirect discourse) — NEVER leave source single quotes (`'...'` from `ko`) or corner brackets (`「...」` from `ja`/`zh`) mixed with spoken dialogue!
  - System / UI / Skill boxes: `[ ... ]` or clean Markdown tables; keep numeric stat alignment exact.
- **`[DEFAULT]` Em-Dash (`—`) vs Ellipsis (`...`):** Use `—` for sudden interruptions or sharp dialogue cuts (`"Don't touch—"`); use `...` for trailing off or hesitation (`"I thought maybe..."`). Avoid AI's habit of stuffing 3–5 em-dashes into every descriptive paragraph!
- **`[HARD]` Zero Unnormalized CJK Punctuation:** Convert `。`，`、`，`……`，`「」`，`【】` cleanly; eliminate spaces before `! ? , . : ;`.

---

## 3. Pronouns, Honorifics & Register Without Grammatical T–V

Because English lacks T–V pronouns (`tu/vous`) and rich kinship pronouns, **hierarchy and intimacy MUST be conveyed through diction, contractions, naming shifts, and honorific policy**:
- **`[STYLE_OPTION]` Lock ONE Honorific Policy at `NEW`:**
  1. `retain_suffix` (`-san`, `-kun`, `-chan`, `-sama`, `-senpai`, `Shixiong`, `Hyung`, `Oppa`) — preferred by ACG/LN/Murim fandoms when clearly documented.
  2. `localize` (`Senior Brother`, `Elder`, `Master`, `Sir`, `Miss`, natural first-name shift) — preferred for broad mainstream fiction.
  3. `adaptive_hybrid` (keep culturally iconic ranks like `Daoist`, `Senpai`, `Shifu`; localize everyday titles like `Mr./Chief/Captain`).
  - `[HARD]` **Never mix policies randomly** (e.g., `Senior Brother Lin` in Ch. 5 and `Lin-shixiong` in Ch. 12)!
- **Compensating for Lost Register Shifts:** When source characters drop from formal (`您` / `敬語` / `존댓말`) to intimate or hostile (`你` / `タメ口` / `반말`), mark the event in English via sudden first-name use (`呼び捨て`), sharper contractions, clipped imperative verbs, or explicit tone cues already implied in source!
- **Singular `they` & Divine `祂`:** Preserve deliberate gender ambiguity using singular `they` or descriptive epithets (`the cloaked figure`); render Chinese divine `祂` with elevated diction or capitalized `He/They` (locked at `NEW`) when reverence is intended.

---

## 4. Transliteration, Numerals & Units

- **Proper Nouns by Source (`[STYLE_OPTION]` locked at `NEW`):**
  - `zh`: Pinyin (`Lin Qing`, `Qi`, `Dao`) without tone marks in prose; translate descriptive titles/sects/techniques consistently (`Golden Core Stage`, `Azure Lotus Sword`). Never mix Wade-Giles (`Tao/Ch'i`) and Pinyin (`Dao/Qi`)!
  - `ja`: Modified Hepburn (`Shinjuku`, `Kenshin`, `Ōsaka` or macron-free `Osaka` — lock macron policy once!). Order: `Family Given` vs `Given Family` locked once at `NEW`.
  - `ko`: Revised Romanization (`Park Jin-woo`, `Hwasan` / `Mount Hua`). In Murim, lock RR vs Pinyin vs Translated once!
- **`[HARD]` Numbers & Magnitudes:**
  - `一万 / 1万 / 1만` = **`10,000`** (`ten thousand`); `一亿 / 1億 / 1억` = **`100,000,000`** (`100 million`, NEVER `1 billion`!); `十亿 / 10億 / 10억` = `1 billion`.
  - Spell out small narrative numbers (`one`–`ten` or `one`–`ninety-nine` per CMOS fiction convention) in prose; keep digits for RPG stats, HP, timers, chapter numbers, and large figures (`35,000`).

---

## 5. English AI-TL Failure Catalog (`* -> en`) — Anti-Slop & Literary Guard

LLMs writing English fiction exhibit notorious "AI prose slop" signatures (`[DEFAULT]` eliminate ruthlessly):
1. **Stock LLM Clichés (`Anti-Slop List`):** *"a shiver ran down his spine"*, *"let out a breath he didn't know he was holding"*, *"a tapestry of"*, *"a symphony of"*, *"palpable tension"*, *"barely above a whisper"*, *"eyes widened in disbelief"*, *"the air crackled with"*, *"it wasn't just X—it was Y"* (overused antithesis formula!).
2. **Verbosity & Over-Explanation:** Inflating a crisp 6-character Chinese/Japanese beat into a bloated 25-word English sentence; adding emotional commentary the author deliberately withheld.
3. **Homogenized Character Voice:** Turning gruff elders, deadpan teens, archaic immortals, and internet trolls into the same polite mid-Atlantic essay prose.
4. **Wrong vs Right Examples:**
   - **Wrong (AI Slop + Magnitude Error):** *"A shiver ran down his spine as he heard the elixir cost two billion spirit stones. 'It's not just expensive—it's a testament to greed,' he whispered, letting out a breath he didn't know he was holding."* (Source: `听说这枚丹药要价两亿灵石，他脊背一凉：“这也太黑了。”`)
   - **Right (Tight, Accurate):** *"A chill shot down his back when he heard the pill cost two hundred million spirit stones. 'That's daylight robbery,' he muttered."*
- **Counter-Example (`[EXCEPTION]`):** If the source author deliberately writes **purple prose, theatrical chuunibyou speeches, or solemn mythic cadence**, do NOT strip away the heightened diction into minimalist Hemingway prose!
- **Ambiguous Case:** English past tense vs historical present in fast combat scenes — maintain consistent baseline narrative tense unless the source makes an intentional framing shift (e.g., diary entry or flashback).

---

## 6. Source-Specific Pitfalls (`Source × en × Genre`)

- **From `zh`:** Audit `亿` (`100 million`, NOT billion), `万/W` (`10,000`), `成` (`10%`), `时辰` (`2 hours`), `差点没` polarity, and four-character idioms (`成语` — render idiomatic force, not wooden glosses like *"draw a snake and add feet"*). Lock cultivation realm tiers once in `MASTER_GLOSSARY.json` (`Golden Core Stage` — never drift to `Jindan Period`!). Watch `他/她` typos and gender stereotyping in danmei/webnovels.
- **From `ja`:** Preserve dual-meaning ruby twists (`｜怪物《ともだち》` — NEVER flatten silently!), decode *wasei-eigo* (`マンション` = apartment, `テンション高い` = hyped, `スマート` = slim), track speaker turns across tagless `「...」` chains, render mimetics (`シーン`, `ドキドキ`, `ジト目`) into crisp verbs/imagery rather than romaji SFX, and convert `里` (~3.93 km) accurately.
- **From `ko`:** Separate `'...'` thoughts (italics) from `"..."` dialogue; disambiguate Murim Hanja homophones (`화산` = Mount Hua, not volcano) and lock RR vs Pinyin; catch `1억` = 100 million won; convert Konglish (`컨디션`, `파이팅`, `멘탈`) idiomatically; signal `반말 <-> 존댓말` shifts via diction and naming drops.
- **From `en` (Polishing / Variant Adaptation):** Harmonize `en-US` vs `en-GB` spelling/lexicon (`torch/flashlight`, `boot/trunk`), repair CP1252 mojibake, and preserve LitRPG stat tables cleanly.

---

## 7. Target Verification Checklist (`W4`)

- [ ] Regional variant (`en-US` / `en-GB`), honorific policy, and name order 100% consistent across batch.
- [ ] `0` `亿/億/억 -> billion` errors; `0` CJK punctuation leaks; `0` unspoken thoughts collapsed into spoken `"..."`.
- [ ] Dialogue voices genuinely distinct across age/status/personality; AI cliché filler pruned without erasing intentional literary flourishes.
- [ ] Dual-meaning ruby (`ja`), `반말/존댓말` shifts (`ko`), and `成语`/pro-drop (`zh`) verified against source.

## Pair-specific examples for setup, terminology and translation

  - **`ko -> zh`:** Check silent thought `'...'` vs spoken dialogue `"..."`, Hangul-only Murim Hanja homophones (`화산파 -> 华山派`, `검기 -> 剑气`, `마교 -> 魔教`), `반말 / 존댓말 / 하오체` speech-level mapping, and `zh-Hans` (`“...”`) vs `zh-Hant` (`「...」`) script/punctuation lock.
   - **`ja -> en`:** Inspect dual-meaning ruby (`｜怪物《ともだち》`), irregular Kanji name readings (`｜月《ライト》` -> Light), *wasei-eigo* traps, and public `Family-san` vs narrator reference vs sudden `呼び捨て` first-name shifts.
  - **`ja -> en`:** Track speaker alternation across tagless `「...」` chains, preserve dual-meaning ruby (`｜怪物《ともだち》`), and register sudden `呼び捨て` or `敬語` drops.
   - **`ja -> en`:** Track speaker alternation across tagless `「...」` dialogue chains, empathy direction in `くれる/もらう`, and adversative passive (`雨に降られた`).
