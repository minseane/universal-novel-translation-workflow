# Target Language Style Guide — Arabic (`ar`)

> **Authorities:** *Library of Arabic Literature Handbook for Editor–Translators* (v5, 2024), Modern Standard Arabic (*Al-Fuṣḥā / الفصحى*) literary publishing norms, W3C EPUB 3 RTL specification (`dir="rtl"` & `page-progression-direction="rtl"`), Unicode CLDR `ar`, and Arabic literary AI-TL comparative studies (FLS / JLT 2025).
> **Rule Tiers:** `[HARD]` Mandatory invariant · `[DEFAULT]` High-confidence baseline · `[STYLE_OPTION]` Lock once at `NEW` · `[EXCEPTION]` Artistic-intent override.

---

## 1. Register Lock (*Al-Fuṣḥā*), RTL Typography & Arabic Punctuation (`[HARD]`)

- **`[HARD]` Modern Standard Arabic (`الفصحى` — MSA) Default:**
  - Use clean, vivid literary **Modern Standard Arabic (`الفصحى`)** across narration and dialogue so readers across the entire Arab world enjoy a unified literary voice. **NEVER mix regional colloquial dialects** (Egyptian, Levantine, Gulf `العامية`) into MSA prose unless the Operator explicitly locks a dialect choice (`[STYLE_OPTION]`).
- **`[HARD]` Arabic Punctuation Marks (NEVER Mix Latin `,` `;` `?`!):**
  - Use **Arabic comma `،` (U+060C)**, **Arabic semicolon `؛` (U+061B)**, and **Arabic question mark `؟` (U+061F)** — NEVER leave Latin `,`, `;`, or `?` inside Arabic sentences!
  - Dialogue quotes: guillemets `«...»` or `"..."` (or `— ` dash dialogue in Arabic print novels — lock ONE at `NEW`).
  - **No space before `،` `؛` `؟` `!` `.` `:`**; space AFTER them (`قال: «هل أنت متأكد؟»`).
- **`[HARD]` RTL & BiDi Integrity (EPUB 3 & Mixed Latin/Numbers):**
  - `rtl: true` mandates `dir="rtl"` on `<html>` (`chXXXX.xhtml`, `nav.xhtml`) and `page-progression-direction="rtl"` on `<spine>` in EPUB 3 exports.
  - Lock numeral style once (`0-9` Western Arabic digits — dominant in modern digital/webnovels — vs `٠-٩` Eastern Arabic-Indic digits); never mix both randomly!
- **`[DEFAULT]` Selective Vocalization (*Tashkīl / التشكيل* — LAL Handbook v5):**
  - Do NOT over-vocalize ordinary prose. Apply minimal diacritics ONLY to: (1) prevent real syntactic/lexical ambiguity (`قُتِلَ` was killed vs `قَتَلَ` killed; `أنتَ` masc. vs `أنتِ` fem.), (2) clarify unfamiliar proper nouns on first occurrence, and (3) place *tanwīn fatḥ* (`ً`) accurately (`قديماً` / `قديمًا`, consistent throughout!).

---

## 2. Mandatory Gender, Dual (`المثنى`) & Honorific System (`[HARD]`)

Arabic is one of the most grammatically sensitive languages for character identity — **even 2nd-person "you" and verbs inflect for gender AND dual number!**
- **2nd-Person & 3rd-Person Gender Agreement (`[HARD]`):**
  - Male singular: `أنتَ` (`تقولُ`, `سيفُكَ`), Female singular: `أنتِ` (`تقولينَ`, `سيفُكِ`).
  - **Dual (`المثنى` — Exactly TWO people!):** `أنتما`, `هما`, `قالا / قالتا`, `السيفان` — AI models trained on English routinely collapse two people into plural `هم / أنتم`! ALWAYS use dual morphology when exactly two characters act!
  - **Non-Human Plurals Take Feminine Singular Agreement (`جمع غير العاقل` — `[HARD]`):** Plural objects, beasts, swords, cities, or spells take **feminine singular** verbs/adjectives (`السيوف الحادة` / `انفتحت البوابات`, NOT masculine plural!).
- **Addressing & Politeness Hierarchy:**
  - Formal/deferential distance uses plural `أنتم` / `حضرتك` / `سيدي` / `يا معلمي` / `أخي الأكبر` / `يا شيخ` / `جلالتك` (royalty) / `سموك` (prince/princess) / `صاحب الفضيلة`.
  - **Theological Caution on `祂` (`[HARD]` Cultural Sensitivity):** In fantasy/mythology/xianxia, Arabic readers strongly reserve `الله` strictly for monotheistic God; translate fictional pagan/cosmic deities (`神 / 祂 / 古神`) as `إله / الآلهة / الكيان القديم / المولى / السيد الأعلى` with respectful pronouns (`هو / حضرته / جلالته`), respecting cultural register cleanly!

---

## 3. Proper Nouns, Arabic Cohesion (`و` / `فـ` / `ثم`) & Numerals

- **Proper Nouns by Source:** Transliterate foreign names phonetically into natural Arabic script (`لين تشينغ`, `هاروكا`, `كيم سوجين`, `آرثر`) and lock exact Arabic spelling on first appearance (watching `ت/ط`, `س/ص`, `ك/ق`, `ف/ڤ`, `ب/پ` consistency — avoid non-standard Persian letters `پ/ڤ/چ` if locking classical Arabic orthography!).
- **Natural Arabic Sentence Flow (`الترابط`):** Arabic prose prefers **VSO (`فعل + فاعل + مفعول`)** for dynamic narrative action (`رفع الشاب سيفه` instead of calqued English SVO `الشاب رفع سيفه` every sentence!), and links narrative clauses cleanly with `و` / `فـ` / `ثم` rather than chopped English micro-sentences.
- **`[HARD]` Numeric Magnitudes:**
  - `一万 / 1万 / 1만` = **`عشرة آلاف` (`10,000`)**.
  - **`一亿 / 1億 / 1억` = `مئة مليون` (`100 مليون`)** — NEVER `مليار` (`10^9`, `10×` error!)!
  - `十亿` / `1 billion` (`en`) = **`مليار`** (`10^9`).
  - Watch Arabic numeral-noun gender polarity (`3–10` take opposite gender of singular noun: `ثلاثة سيوف` vs `ثلاث مدن`)!

---

## 4. Arabic AI-TL Failure Catalog (`* -> ar`)

| # | Failure Mode | Source Trigger | Bad AI Output | Natural Literary `ar` |
|---|---|---|---|---|
| 1 | **Latin `,` / `?` Leaked Into Arabic (`[HARD]`)** | Dialogue question | `قال: "هل أنت متأكد?, لا أصدق!"` | `قال: «هل أنت متأكد؟ لا أصدق!»` |
| 2 | **Wrong 2nd-Person Gender & Missing Dual (`[HARD]`)** | Speaking to a female character, or referring to 2 companions | `هل أنت جاهز يا أختي؟ هم ذهبوا معاً.` (Masc. verb + plural!) | `هل أنتِ جاهزة يا أختي؟ لقد ذهبا معاً.` (Fem. + Dual!) |
| 3 | **`亿 -> مليار` `10×` Error (`[HARD]`)** | `zh`: `三亿灵石` | `ثلاثة مليارات حجر روحي` | `ثلاثمئة مليون حجر روحي` |
| 4 | **Passive `تم + مصدر` Overuse (Journalistic AI Calque)** | `en`: *"The gate was sealed and the city was saved."* | `تم إغلاق البوابة وتم إنقاذ المدينة.` (Sounds like a bureaucratic news bulletin!) | `أُغلِقَتِ البوابةُ ونَجَتِ المدينة.` (Authentic literary Arabic!) |
| 5 | **Wrong Non-Human Plural Agreement** | `en`: *"The ancient runes glowed brightly."* | `الرموز القديمة أضاءوا بشدة.` (Ungrammatical human plural!) | `أضاءت الرموز القديمة بوهج ساطع.` (Feminine singular!) |

- **Counter-Example (`[EXCEPTION]`):** `تم + مصدر` IS acceptable inside a **modern bureaucratic report, police file, or LitRPG system notification** (`[تم تفعيل المهارة]`, `[تم إكمال المهمة]`), where crisp system-UI tone is deliberate! Never use it for dramatic literary narration.
- **Ambiguous Case:** English/Chinese `"god / deity"` in polytheistic xianxia or Cthulhu fiction -> ALWAYS use `إله / آلهة / كيان علوي` (never `الله`) to preserve both fantasy authenticity and Arabic reader comfort.

---

## 5. Source-Specific Pitfalls (`Source × ar × Genre`)

- **From `zh`:** Guard `1亿 -> مئة مليون` (NEVER `مليار`). Check agreement early. Record gender only when supported. Preserve intended ambiguity (Arabic inflects BOTH 2nd and 3rd person); convert stacked `的` chains into clean Arabic `إضافة` / relative `الذي/التي` structures; render `祂` cleanly (`الكيان / السيد / هو` with elevated respect).
- **From `ja`:** Convey `役割語` and `敬語` via Arabic elevated vs direct registers (`سيدي / يا معلمي / يا فتى / أيها الأحمق`); preserve dual-meaning ruby twists; decode *wasei-eigo* (`マンション` = شقة / مبنى سكني, NOT قصر!).
- **From `ko`:** Separate `'...'` thoughts from `«...»` speech; guard `1억 -> مئة مليون`; render `반말/존댓말/하오체` shifts cleanly through Arabic formality and vocatives; keep Murim terms consistent.
- **From `en`:** Break English SVO monotony with natural Arabic VSO narrative clauses; kill `تم + مصدر` journalistic passives in prose; enforce dual (`المثنى`) and non-human feminine-singular agreement; translate `1 billion -> مليار`; watch English idioms & phrasal verbs.

---

## 6. Target Verification Checklist (`W4`)

- [ ] `100%` Arabic punctuation (`،` `؛` `؟`) — `0` Latin `,` `;` `?` leaks; consistent numeral system (`0-9` vs `٠-٩`); EPUB 3 `dir="rtl"` & `page-progression-direction="rtl"` valid.
- [ ] `100%` gender agreement (2nd & 3rd person), dual (`المثنى`) for pairs, and feminine-singular for non-human plurals.
- [ ] `0` `亿/억 -> مليار` errors; `0` mixed colloquial dialect inside MSA prose; `تم + مصدر` confined to UI/system logs only.
- [ ] Selective *tashkīl* applied where ambiguity exists (`أنتَ/أنتِ`, `قُتِلَ/قَتَلَ`) without over-vocalizing body prose.
