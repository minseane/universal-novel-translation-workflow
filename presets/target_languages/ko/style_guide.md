# Target Language Style Guide — Korean (`ko`)

> **Authorities:** National Institute of Korean Language (국립국어원 / NIKL) Loanword Orthography (`외래어 표기법`) & Spacing Standards (`한글 맞춤법`), Munpia/KakaoPage/Ridibooks webnovel editorial conventions, and Unicode CLDR `ko`.
> **Rule Tiers:** `[HARD]` Mandatory invariant · `[DEFAULT]` High-confidence baseline · `[STYLE_OPTION]` Lock once at `/new` · `[EXCEPTION]` Artistic-intent override.

---

## 1. Typography, Dialogue vs Thought & Webnovel Pacing (`[HARD]`)

- **Spoken Dialogue vs Internal Monologue (`[HARD]`):**
  - Spoken dialogue: `"..."` or `“...”` (Korean webnovels strongly prefer straight `"..."` or curved `“...”`).
  - Unspoken internal thought: `'...'` or `‘...’` — strictly separated from spoken quotes!
  - System / Status windows / Skill names: `[ ... ]`, `< ... >`, `『 ... 』` (keep clean consistent delimiters).
  - Ellipsis: `……` or `...` (lock ONE style at `/new`, default `...` in webnovels).
- **Spacing (`띄어쓰기`) & NFC Hangul:** Maintain standard Korean word spacing (particles attached directly to preceding nouns; bound nouns like `수`, `것`, `때` spaced after modifiers: `할 수 있다`, `그럴 때`). Normalize NFC Hangul so decomposed Jamo never break glossary/radar checks.
- **Narration Ending Lock:** Use literary plain form **`해라체` (`~다 / ~했다`)** for standard third-person narration (never mix `해요체` into third-person narration unless writing a deliberate conversational first-person narrator!).

---

## 2. Speech-Level Hierarchy (`존댓말 / 반말 / 하오체`) & `받침` Particle Agreement (`[HARD]`)

- **4-Tier Directed Speech Matrix (`A -> B` ≠ `B -> A`):**
  1. **`반말` (`~어/아`, `~야`, `너/네가`):** Close peers, juniors, enemies, inner thoughts.
  2. **`해요체` (`~어요/아요`):** Everyday polite speech, colleagues, polite strangers.
  3. **`하십시오체` (`~습니다/ㅂ니다`):** Formal hierarchy, military, guild superiors, nobility, court retainers.
  4. **`하오체 / 하게체` (`~하오`, `~구려`, `~하게`):** **Essential for `zh -> ko` Wuxia/Xianxia/Historical (`무협 / 선협 / 사극`)!** Elders and peers in Murim/ancient settings sound jarringly modern if rendered in contemporary `해요체`.
- **`[HARD]` Postpositional Particle Harmony (`조사 받침 일치` — Major AI Inflection Trap!):**
  - Korean particles change strictly based on whether the preceding syllable ends in a **final consonant (`받침`)** or a **vowel**:
    - Topic: `은` (after consonant) vs `는` (after vowel) — `린청은` vs `리나는`
    - Subject: `이` vs `가` — `아서가` vs `알렌이`
    - Object: `을` vs `를` — `검을` vs `마법을`
    - Instrument/Direction: `으로` vs `로` (NOTE: `ㄹ` final takes `로`, NOT `으로`! `길로`, `서울로`, NOT `길으로`!)
  - When glossary replacement swaps a proper noun (e.g., changing `클로드` [no 받침] to `클라우스` [no 받침] or `아르투르` [no 받침] to `아서` or `린` [받침 ㄴ]), **ALWAYS audit and update EVERY attached particle** (`은/는`, `이/가`, `을/를`, `와/과`, `으로/로`, `이야/야`)!

---

## 3. Proper Noun Transliteration & Sino-Korean (`음독`) Policy

- **`[STYLE_OPTION]` Strategy by Source:**
  - **`zh`:** **Genre-dependent!**
    - *Xianxia / Wuxia / Historical (`선협 / 무협 / 고대`):* Read Chinese characters via **Sino-Korean (`한자 음독`)** (`金丹 -> 금단`, `筑基 -> 축기`, `青莲剑 -> 청련검`, `李白 -> 이백`) — standard for Korean martial/cultivation readers!
    - *Modern Urban / Contemporary (`현대`):* NIKL Chinese loanword Hangul transcription (`베이징`, `리밍`) per editorial convention — lock once at `/new`!
  - **`ja`:** Follow NIKL Japanese-to-Hangul orthography (`도쿄`, `하루카`, `가즈토` — NIKL writes word-initial Japanese `ka/ta/pa` as `가/다/바` without aspiration, e.g., `도쿄` not `토쿄`, `가즈토` not `카즈토`; if webnovel fan convention `카즈토` is preferred, lock that `[STYLE_OPTION]` consistently at `/new`!).
  - **`en`:** Follow NIKL English-to-Hangul orthography (`아서`, `엘레나`, `던전`, `헌터`, `스킬`) consistently across chapters.
- **`[HARD]` Numbers:** `1 billion` (`en`) = **`10억`** (NEVER `1억`!); `10,000` = **`1만`**.

---

## 4. Korean AI-TL Failure Catalog (`* -> ko`) — Anti-Translationese (`번역투`)

| # | Failure Mode | Source Trigger | Bad AI Output (`번역투`) | Natural Literary `ko` |
|---|---|---|---|---|
| 1 | **Wrong `받침` Particle After Name** | Glossary swap to `린` (받침 ㄴ) or `길` (받침 ㄹ) | `린는 길으로 걸어갔다.` (Ungrammatical!) | `린은 길로 걸어갔다.` |
| 2 | **Robotic `당신` & `그/그녀` Spam** | `en`: *"He looked at her and said, 'You can't leave.'"* | `그는 그녀를 보며 말했다. "당신은 떠날 수 없어."` (`당신` clashes violently with `반말` `없어`!) | `그는 그녀를 바라보며 입을 열었다. "넌 못 떠나."` (Or use character names + natural speech level!) |
| 3 | **Japanese `の -> ~의` & Passive `~에 의해` Calque** | `en`/`ja` chained possessives & passives | `그의 손에 의해 열려진 오래된 문...` | `그가 열어젖힌 낡은 문...` (Active Korean verb!) |
| 4 | **Modern `해요체` in Ancient/Xianxia Setting** | `zh` elder speaking: `小友，随老夫来吧。` | `"꼬마 친구, 저를 따라오세요."` (Breaks genre immersion!) | `"소우, 노부를 따라오게."` (Authentic `하게체/하오체`!) |
| 5 | **English `~들` Plural Overuse** | `en`: *"Three knights drew their swords."* | `세 명의 기사들이 그들의 검들을 뽑았다.` | `기사 셋이 검을 뽑아 들었다.` (Korean drops redundant `~들` after numbers!) |

- **Counter-Example (`[EXCEPTION]`):** `당신` IS authentic in two specific contexts: (1) affectionate married couples speaking politely (`여보/당신`), or (2) icy formal confrontation/defiance (`"당신이 뭔데!"`). Do NOT ban `당신` globally — audit whether its speech-level matches the sentence ending!
- **Ambiguous Case:** `zh -> ko` proper names in modern novels set in China (`北京 -> 베이징` vs historical `북경`) — keep modern geography in contemporary pronunciation while historical/martial names use Sino-Korean `음독`.

---

## 5. Source-Specific Pitfalls (`Source × ko × Genre`)

- **From `zh`:** Lock Sino-Korean (`음독`) vs phonetic Hangul by genre; convert `一亿 -> 1억` (exact match!), `一万 -> 1만`; avoid stiff Chinese word-order calques (`把/被`); watch Sino-Korean false friends where Korean Hanja words shifted meaning (`공부` study vs `功夫` martial arts/effort, `방편` means vs `方便` convenient/restroom, `인사` greeting vs `人事` personnel).
- **From `ja`:** Eliminate excessive `~의` (`の`), `~하는 것` (`〜こと`), and double-passive calques (`~되어지다` -> `~되다`); watch Japanese-Korean Sino false friends (`수지` vs `手紙` letter -> `편지`, `공부` vs `勉強` exact match, `장부` vs `丈夫` sturdy -> `튼튼하다`, `애인` lover vs `愛人` mistress); map `役割語` cleanly into Korean pronouns/endings (`わし -> 노부/이 몸`, `お嬢様 -> ~랍니다/~시지요`).
- **From `en`:** Strip `그/그녀/그것` and `~들` plural overuse; recast inanimate subjects (`"Fear gripped him"` -> `공포가 그를 사로잡았다` -> better: `그는 공포에 사로잡혔다`); convert `1 billion -> 10억`; map flat `I/you` onto the 4-tier speech matrix; separate italics internal thoughts into `'...'`.
- **From `ko` (Editorial Polish):** Preserve NFC Hangul, `띄어쓰기`, and `받침` particle harmony after glossary edits.

---

## 6. Target Verification Checklist (`W4`)

- [ ] `100%` of `받침` particles (`은/는`, `이/가`, `을/를`, `와/과`, `으로/로`) match preceding proper nouns and glossary terms.
- [ ] Spoken `"..."` vs internal thought `'...'` strictly separated; `해라체` narration consistent.
- [ ] Speech levels (`반말 / 해요체 / 하십시오체 / 하오체`) match directed character pairs with `0` `당신 + 반말` clashes.
- [ ] `0` `번역투` (`~에 의해`, `~되어지다`, excessive `~의`/`~들`, `그/그녀` spam) and `0` `billion -> 1억` errors.
