# Target Language Style Guide — Vietnamese (`vi`)

> **Authorities:** Vietnamese publishing & literary editorial standards (NXB Trẻ / Nhã Nam conventions), Unicode CLDR `vi`, Sino-Vietnamese lexicography (semantic shift studies), and empirical Vietnamese webnovel translation craft (`0` platform-specific branding — neutral across all publishing channels).
> **Rule Tiers:** `[HARD]` Mandatory invariant · `[DEFAULT]` High-confidence baseline · `[STYLE_OPTION]` Lock once at `NEW` · `[EXCEPTION]` Artistic-intent override.

---

## 1. Variant, Orthography & Register Calibration (`vi-VN`)

- **`[STYLE_OPTION]` Neutral Standard Vietnamese:** Default to standard literary Vietnamese accessible nationwide; lock regional flavoring (Northern vs Southern colloquial particles like `nhé/nhỉ/ạ` vs `nha/nè/hen`) ONLY when characterizing regional dialects or explicitly requested at `NEW`.
- **Tone-Mark & Spelling Consistency (`[DEFAULT]`):** Lock modern vs classical spelling conventions once (`i/y` in `kỹ/kĩ`, `lý/lí`, `tỷ/tỉ`, `kỳ/kì`; NFC Unicode normalization mandatory so diacritics never break search or radar!).
- **Sino-Vietnamese vs Native Vietnamese Balance by Genre:**
  - *Xianxia / Historical / Court / Murim:* Retain authentic Sino-Vietnamese for cultivation realms, court ranks, martial techniques, and idioms, while keeping everyday narrative verbs/adjectives crisp natural Vietnamese.
  - *Modern / Urban / Light Novel / Hunter / Sci-Fi:* Keep Sino-Vietnamese restrained to preserve crisp contemporary cadence, eliminate archaic convert-ese (`ngươi/ta`, `bất quá`, `nhất thời`, `liên mang`), and render dialogue in authentic modern Vietnamese.
  - **Two-Sided Lexical Guardrail:** Avoid both opaque/homonym Sino-Vietnamese that misleads Vietnamese readers and flat/overly colloquial native downgrades that cheapen dignified titles or worldbuilding.

---

## 2. Dialogue Typography & Punctuation

- **`[STYLE_OPTION]` Dialogue Quote Style (lock once at `NEW`):**
  - Default webnovel/digital fiction: `"..."` or `“...”` (nested `'...'` / `‘...’`), one speaker per paragraph.
  - Traditional print/literary alternative: `— ` (em-dash dialogue opener) or `«...»` (French-influenced Vietnamese classics).
- **`[HARD]` Function-First Punctuation, Titles & Multi-Paragraph Dialogue:** Before normalizing quotes, brackets, or dividers, ask who can read the line, who replies, and whether the scene continues (alerts locate checks, not permission to delete). Normalize only genuine spoken dialogue per the novel's lock; for multi-paragraph speech by the same speaker, open the quote at each paragraph and close only on the final paragraph. Format chapter titles in natural Vietnamese Sentence Case (`Chương N:`, capitalizing sentence start, post-`!`/`?`, and proper names) per book lock rather than rigid Title Case; drop Chinese middle dots (`·`) inside Western names while keeping standard initial periods. Convert `……` -> `...` (keeping standalone scene breaks distinct), `1、` -> `1. `, strip fullwidth CJK spaces (`　`), and remove stray spaces before `! ? , . : ;` and inside brackets. Do not insert `——`, paired `— ... —` asides, or AI SFX dashes (`"Leng keng — tiếng chuông..."` -> natural prose). Keep a single `—` only for a real break/interruption in the source or when the book locks `— ` dialogue openers. Prefer flowing prose or `, : ; . ... (...)`.
- Choose interjections by speaker and mood. Keep deliberate echoes and catchphrases, and revise mechanical repetition.
- **UI & Non-Prose Channels:** Read function before styling — do not force non-system `【...】` (notebooks, inscriptions, forum titles, ironic emphasis, author notes) into game UI; keep genuine system boxes (`[...]` / `【...】` per profile), text messages, and forum threads cleanly separated from narration, and never let an afterword divider auto-strip following story content.

---

## 3. Directed Pair-Wise Pronoun Matrix (`CAST_RELATIONS.json` — `[HARD]` Core Vietnamese Craft!)

Vietnamese has one of the richest **asymmetric social pronoun systems** in the world (`A -> B` ≠ `B -> A`). Pronouns carry age, kinship, hierarchy, intimacy, gender, irony, and hostility all at once:
- **`[HARD]` Lock Directed Pairs + Shift Triggers in `CAST_RELATIONS.json`:** Never map source `you / 你 / あなた / 너` onto a single flat `tôi – bạn`! Record exact `Speaker -> Addressee` pairs and `Chapter Range` transitions (`tôi – anh` -> `em – anh` after confession; `tại hạ – đạo hữu` -> `ta – ngươi` on betrayal; `tôi – cậu` -> `tao – mày` in rage).
- **Third-Person Distance, Honorifics & Pronoun Disambiguation:** Distinguish warm/close (`anh`, `cô`, `cậu`, `em`, `ông`, `bà`), classical/neutral distance (`hắn`, `nàng`, `y`, `chàng`), contemptuous/rough (`gã`, `ả`, `tên đó`, `lão`), inanimate/monster (`nó`), and **elevated reverence (`Ngài` for `祂` or revered deities/monarchs per book lock vs lowercase `ngài` for ordinary nobles/officials — never turn one word into a rigid divinity-only law, and avoid two adjacent capitalized `Ngài`s referring to different entities)**. Compare narration against direct address and before/after status changes: respectful rank address does not establish divinity, later titles must not be pulled backward, and ironic or locked choices stand. In third-person narration prefer `Hoàng đế/Nữ đế + <Name>` over stiff `Bệ hạ + <Name>` (reserve `Bệ hạ` for direct address). When two visible characters share the same pronoun adjacently and risk ambiguity, name one explicitly while still preserving deliberate hidden identity.
- **Kinship Precision (`[HARD]`):** Distinguish paternal vs maternal elders (`bác` older uncle/aunt, `chú` father's younger brother, `cô` father's sister, `cậu` mother's brother, `dì` mother's sister) — never collapse all older men into `chú`!
- Check rank and direction in `ban tặng` vs `dâng lên`. Follow established address order (e.g., Western/modern `Đại nhân + name` vs. classical Sino-Vietnamese `name/title + đại nhân`). Avoid doubled titles or classifiers such as `anh Minh ca`, `Ngài Đấng` or `Núi X Sơn`.
- **Anti-Stereotype Rule (`[HARD]`):** Never guess romantic roles (`anh – em`) or character gender from genre tags (`danmei/romance`) alone; if the source intentionally conceals gender, use names, titles, or natural Vietnamese subject ellipsis until canon confirms.

---

## 4. Proper Nouns, Numerals & Units

- **Proper Noun Strategy by Source (`[HARD]` do NOT apply Sino-Vietnamese blindly to non-Chinese names!):**
  - **`zh`:** Sino-Vietnamese (`Hán–Việt`) by exact Hanzi (verify multi-reading surnames `单 -> Thiện`, `解 -> Giải`, `查 -> Tra`, `区 -> Âu`, `乐 -> Nhạc`, never guess from Pinyin!); keep Latin/official localized forms for Western names and established game/ACG IPs.
  - **`ja`:** Keep Hepburn Romaji (`Haruka`, `Shinjuku`, `Kenshin`) — **NEVER convert Japanese names into Sino-Vietnamese** (unless translating a deliberately historical pre-modern chronicle where Operator explicitly locks it!).
  - **`ko`:** Keep Revised Romanization (`Jin-woo`, `Seoul`, `Hunter`) for modern/Hunter/RoFan; use verified **Sino-Vietnamese (`Hán–Việt` via Hanja roots)** ONLY for Murim/historical genres when locked at `NEW` (`Hoa Sơn phái`, `Ma Giáo`, `Kiếm Khí`).
  - **`en`:** Keep original Latin personal names; localize descriptive guild/skill/place titles cleanly where natural.
- **`[HARD]` Numeric Magnitudes:** `1万 / 1만` = `1 vạn` (`10.000`); **`1亿 / 1億 / 1억` = `100 triệu` (`một trăm triệu`, NEVER `1 tỷ`!)**; `10亿` = `1 tỷ`; `3.5W` (`zh`) = `35.000`; `一成` = `1 phần` (`10%`); `一个时辰` = `1 canh giờ` (`2 tiếng`, NOT `1 tiếng`!).

---

## 5. Vietnamese AI-TL Failure Catalog (`* -> vi`) — Anti-Convert & Anti-Calque

1. **Convert-ese Syntax & Padding:** Stacked modifiers before nouns, overused `bị/được` passive calques (`được anh ấy nhìn thấy` instead of `anh ấy nhìn thấy`), `một cách + adj` (`một cách lạnh lùng` -> `lạnh lùng`), `tiến hành + verb` (`tiến hành tấn công` -> `tấn công`), `lập tức liền`, `vô ngữ`, `củ kết`, `đối với ... mà nói`.
2. **Sino-Vietnamese False Friends (`zh -> vi`):** `方便` = tiện / đi vệ sinh (NOT *phương tiện*), `对象` = người yêu (NOT *đối tượng*), `便宜` = rẻ / kiếm hời (NOT *tiện nghi*), `到底` = rốt cuộc (NOT *đáo để*), `小心` = cẩn thận (NOT *tiểu tâm*), `大方` = hào phóng / tự nhiên (NOT *đại phương*), `夫人` (phu nhân) ≠ `妇人` (đàn bà).
3. **Robotic `en -> vi` Calques:** Translating `I / you` as `tôi – bạn` between lovers or mortal enemies; translating `"Oh my god"` / `"Damn it"` stiffly as *"Ôi Chúa ơi của tôi"* / *"Chết tiệt nó"*; literal phrasal verbs.
4. **Wrong vs Right Examples:**
   - **Wrong (Convert + False Friend + Magnitude):** *"Hắn một cách lạnh lùng nhìn đối tượng của mình nói: 'Cái này giá hai tỷ tệ, quá không tiện nghi!'"* (Source `zh`: `他冷冷地看着自己的对象说：“这个要两亿块，太不便宜了！”`)
   - **Right (Natural Vietnamese):** *"Anh lạnh lùng nhìn người yêu mình nói: “Cái này giá hai trăm triệu tệ, chẳng rẻ chút nào đâu!”"*
- **Counter-Example (`[EXCEPTION]`):** Do NOT auto-delete `hắn`, `nàng`, `liền`, `bất quá` with a global banned-word filter — in classical xianxia/wuxia narration they are idiomatic! Likewise, keep deliberate `bị` when expressing genuine suffering/adversative passive (`bị mưa ướt sũng`, `bị phản bội`).
- **Ambiguous Case:** Sentence-initial pronoun capitalization after opening dialogue quotes (`“Hắn đi rồi.”`) vs lowercase mid-sentence (`anh nói: “...”, rồi quay đi`) — never let a mechanical regex lowercase proper names or uppercase narrative tags (`— anh khẽ nói.`).

---

## 6. Source-Specific Pitfalls (`Source × vi × Genre`)

- **From `zh`:** Balance Sino-Vietnamese by sentence layer; catch Sino-Vietnamese false friends (`方便`, `对象`, `便宜`, `到底`, `夫人/妇人`, `欣慰` = an lòng vs `安慰` = an ủi, contextual `器官` body organ/viscera — not forcing every biological organ to *nội tạng* — vs `机关` agency/mechanism, and `人均` = *ai nấy đều* in general prose vs *bình quân đầu người* in statistics); verify polysemy in context per `W2` (`深渊`, `影`, `有毒`, `高达`) and `longest-match first`; verify `祂 -> Ngài`, `1亿 -> 100 triệu`, `差点没` polarity, and `不是…而是`.
- **From `ja`:** NEVER Sino-Vietnamese Japanese names or katakana loanwords; exploit Vietnamese's rich pronoun/particle system (`ạ/nhé/đấy/chứ/nhỉ/đi/hả`) to convey `役割語` (`俺/僕/私/わし/お嬢様`) and `敬語` shifts; preserve dual-meaning ruby twists; decode *wasei-eigo* (`マンション` = chung cư, `テンション高い` = sung sức/phấn khích).
- **From `ko`:** Render `반말 / 해요체 / 하십시오체 / 하오체` through phrasing and particles. Choose Vietnamese pronouns from the relationship and contextual uses of `형/오빠/누나/언니/선배`; separate Murim Hanja Sino-Vietnamese (`Hoa Sơn`, `Ma Giáo`, `Nội Công`) from modern Hunter loanwords (`Hunter`, `Dungeon`, `Guild`); separate `'...'` thoughts from `"..."` speech; audit `1억 -> 100 triệu`.
- **From `en`:** Expand flat `I / you` via the directed `CAST_RELATIONS.json` matrix; break nested `which/that` relative clauses into crisp Vietnamese clauses; drop forced `bị/được` passives; render English emphasis italics (`*you*`) with Vietnamese focus particles (`chính anh`, `đâu phải anh`).

---

## 7. Target Verification Checklist (`W4`)

- [ ] Directed pair-wise pronoun matrix (`A -> B` ≠ `B -> A`) and all relationship shift triggers honored with `0` silent drift.
- [ ] `0` `亿/億/억 -> tỷ` errors; `0` Sino-Vietnamese false friends (`đối tượng`, `phương tiện`, `tiện nghi`, `đáo để`); `0` Japanese names wrongly turned Sino-Vietnamese.
- [ ] Clean NFC Vietnamese diacritics, function-first quote/bracket normalization (only normalize true spoken dialogue per book lock; keep channel/scene boundaries intact), `0` CJK punctuation or convert-ese (`một cách + adj`, `tiến hành + V`).
- [ ] Speech register matches genre and scene layer (modern dialogue vs archaic court vs system UI vs forum banter).

## Pair-specific examples for setup, terminology and translation

- **`zh -> vi`** Check `他/她/它/祂` (`祂 -> Ngài`) and directed pronouns in `CAST_RELATIONS.json`. Balance Sino-Vietnamese and modern Vietnamese by genre. Render `1亿` as `100 triệu` (`10亿` = `1 tỷ`), never `1亿` as `1 tỷ`.
- Read ambiguous terms, puns, short forms (`深渊`, `影`, `高达`), and surname/common-word collisions in scene context before deciding; follow `W2_TERMINOLOGY.md` for how multi-sense entries and cues are stored and carried through Direct and W4. Never replace them unconditionally.
- Verify surname readings by Hanzi (`单 -> Thiện`, `解 -> Giải`, `区 -> Âu`). Respect `profanity_policy` and register. Do not blindly freeze slang or censored homophones (`J8`, `草`, `你M`) in `NEGATIVE_KEEP.jsonl`.
- In `未必是他让她走的`, keep open who asked her to leave. In `他差点没摔倒，幸好扶住了门框`, the doorframe confirms he stayed upright.
- Check platform traps such as Fanqie PUA `U+E000..U+F8FF`, JJWXC `作话`, Qidian `二合一` and 69shuba headings.
- For a sect elder try `bản tọa / lão phu / tiền bối` as the actual speaker permits. Court roles distinguish `Trẫm / Thần / Hạ quan / Mạt tướng / Bản cung / Thần thiếp`. Resolve explicit source identity before choosing a classical or modern reading.
