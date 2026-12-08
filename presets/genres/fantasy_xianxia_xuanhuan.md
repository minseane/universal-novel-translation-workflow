# Genre Seed — Fantasy, Xianxia, Xuanhuan, Wuxia & Murim (`fantasy_xianxia_xuanhuan`)

> **Scope:** Language-neutral genre seed covering Eastern Cultivation (*Xianxia / Xuanhuan*), Martial Arts (*Wuxia / Murim*), and Western High/Progression Fantasy across any `Source × Target` language pair. Read once at `/new` (`Zero Live-Link`) and consultable on demand via Cold-Shelf Reference if a long novel enters a fantasy arc later.
> **Rule Tiers:** `[HARD]` Mandatory invariant · `[DEFAULT]` High-confidence baseline · `[STYLE_OPTION]` Lock once at `/new` · `[EXCEPTION]` Artistic-intent override.

---

## 1. Terminology & Worldbuilding Hierarchy (`[HARD]`)

Fantasy and cultivation novels fail primarily through **entity & tier drift across hundreds of chapters** (empirically confirmed as the #1 AI failure tier in long-form webnovel studies):
- **`[HARD]` Lock the Power-Tier Ladder Verbatim From Source:** Record the exact novel's realm stages, sub-stages, mana/qi tiers, artifact grades, currencies, and sect ranks in `MASTER_GLOSSARY.json` during `W2`. **NEVER substitute a memorized cultivation ladder from another famous series!**
- **`[HARD]` Longest-Match Compounds:** Sort glossary slices longest-match first so multi-word techniques, artifacts, and sect titles never get broken apart by shorter component entries (`Azure Lotus Sword Art` before `Azure Lotus`).
- **`[STYLE_OPTION]` Naming & Transliteration Strategy (3D `Source × Target × Genre` Interaction):**
  - **Sino-sphere & SE-Asian Targets (`vi`, `ko`, `ja`, `th`, `id`):** Decide explicitly at `/new` between classic cultural reading (`Hán–Việt`, Sino-Korean `음독`, Kanji+ruby, Teochew/Hokkien *silat*) vs modern phonetic Pinyin/RR — NEVER mix both inside the same novel!
  - **Western & Cyrillic/Arabic/Indic Targets (`en`, `es`, `pt`, `fr`, `de`, `it`, `ru`, `ar`, `tr`, `hi`):** Decide once between **Pinyin/RR + Translated Titles** (`Golden Core Stage`, `Secte du Mont Hua`, `Стадия Золотого Ядра`, `स्वर्ण क्रोड`) vs **Full Romanization/Transcription** (`Jindan`, `Murim`). For Korean **Murim**, lock Korean RR (`Hwasan`, `Murim`) vs Chinese Pinyin (`Huashan`, `Wulin`) vs Translated (`Mount Hua`) ONCE at `/new`!

---

## 2. Voice, Hierarchy & Archaic Register Calibration

- **`[DEFAULT]` Contrastive Register by Social Station:**
  - *Elders, Sect Masters, Sovereigns, Immortals:* Measured, authoritative, dignified cadence; in T–V/archaic-capable targets, unlock the elevated tier (`de` `Ihr`, `it` `Voi`, `ko` `하오체`, `th` `ข้า/ท่าน/ขอรับ`, `vi` `bản tọa / lão phu / tiền bối`, `ja` `わし/余`).
  - *Outer Disciples, Wandering Rogues, Tavern Banter:* Brisk, grounded, earthy dialogue — avoid pumping stiff mock-Shakespearean prose into casual market scenes!
  - *Action & Combat:* Tight sentences, kinetic verbs, clean spatial choreography; avoid bloated adjective chains.
- **`[HARD]` Directed Seniority Matrix (`A -> B` ≠ `B -> A`):** Martial brotherhoods (`Senior Brother / Junior Sister` / `师兄` / `사형`) follow **order of entry into the sect**, NOT biological age. Record public-vs-private shifts and betrayal shifts (`Senior Brother` -> full name / hostile pronoun).

---

## 3. Recurring Genre Failure Families & Counter-Examples

1. **Numeric Magnitude Drift (`[HARD]`):** Cultivation lifespans, army counts, auction bids, and spirit-stone treasuries routinely run into `万` (`10^4`) and `亿/億/억` (`10^8` — 100 million, NEVER 1 billion / `billón` / `miliar` / `миллиард` / `milliard` / `अरब`!). Check every large figure!
2. **Ordinary-Word vs Technique/Realm Polysemy (`Branch B/C`):** Words like *dao/way*, *qi/air*, *realm*, *tribulation*, *core*, *abyss*, or *breakthrough* appear in both technical cultivation senses and ordinary prose — put them in `W4_WATCHLIST` rather than blind global replacement!
3. **Homophone Traps (`ko` Murim & `zh`):** Hangul-only `화산` (`Mount Hua` vs *volcano*) and `마교` (`Demonic Cult` vs *magic school*), or `zh` `灵气` (ambient spiritual energy) vs `灵器` (spirit-tier artifact) require genre-aware disambiguation.
4. **Right vs Wrong Pattern:**
   - *Wrong:* Drifting `金丹期` across chapters as `"Golden Core Period"` (Ch. 5) -> `"Gold Pill Stage"` (Ch. 42) -> `"Jindan Realm"` (Ch. 90), and using modern corporate politeness (`Sie` / `Lei` / `해요체` / `tôi – bạn`) for an ancient sect patriarch.
   - *Right:* Locking ONE target string in `MASTER_GLOSSARY.json` and matching the target language's authentic archaic/martial register.
5. **Counter-Example (`[EXCEPTION]`):** If a protagonist is a **modern transmigrator (`isekaied` / `xuyên không`)** inside a cultivation world, preserve the deliberate contrast between their **modern internal monologue** and the **archaic speech of native elders** — do NOT force archaic diction onto their modern inner voice!
6. **Ambiguous Case:** Fictional deities/immortals in targets with strict monotheistic vocabulary (`ar` `الله` vs `إله / كيان علوي`) — respect target theological register while preserving mythic awe.

---

## 4. Concrete 3D Interaction Patterns (`Source × Target × Fantasy/Xianxia`)

| Same Source Motif | Target A Rendering | Target B Rendering | Why the 3D Interaction Matters |
|---|---|---|---|
| `zh` cultivation realm `金丹期` + `三亿灵石` | `vi`: `Kim Đan kỳ` + `ba trăm triệu linh thạch` (Sino-Vietnamese) | `ru`: `стадия Золотого Ядра` + `триста миллионов духовных камней` (translated realm + Palladius names) | Mixing Pinyin/Sino-Vietnamese or misreading `亿` breaks genre immersion and causes `10×` value errors. |
| `ko` Murim sect `화산파 검기` | `vi`: `kiếm khí Hoa Sơn phái` (verified Hanja Sino-Vietnamese) | `en`: `Mount Hua Sect's sword qi` (or locked RR `Hwasan`) | Never read `화산` as literal *volcano* (`火山` homophone!) and never mix RR with Pinyin in the same novel. |
| Elder formal address (`师尊 / 장로`) | `de`: archaic **`Ihr`** (`Ihr wisst, Meister`) | `ko`: **`하오체 / 하십시오체`** (`노부를 따라오게`) | Modern corporate `Sie` (`de`) or `해요체` (`ko`) ruins ancient martial hierarchy. |

---

## 5. Verification Checklist (`W2` / `W4`)

- [ ] `100%` of cultivation realms, sub-tiers, sects, techniques, artifacts, and currencies match `MASTER_GLOSSARY.json` (`0` drift).
- [ ] `0` `万/亿/억` numeric scale errors (`10×` / `10,000×`) across auction bids, lifespans, and battle counts.
- [ ] Seniority and elder/disciple register (`A -> B` ≠ `B -> A`) match target archaic/honorific conventions (`0` corporate politeness leaks).
- [ ] Transmigrator modern inner voice (if present) kept distinct from native archaic dialogue (`[EXCEPTION]`).
