# Genre Seed — Historical, Military, Court Intrigue & Tech-Uplift (`historical_military`)

> **Scope:** Language-neutral genre seed for historical fiction (authentic or alternate-history), military campaigns, court politics, palace/noble-household intrigue (*cung đấu / trạch đấu*), historical slice-of-life/farming (*điền văn*), and historical technology-uplift (*industrial/sci-tech transmigration*). Read once at `/new` (`Zero Live-Link`).
> **Rule Tiers:** `[HARD]` Mandatory invariant · `[DEFAULT]` High-confidence baseline · `[STYLE_OPTION]` Lock once at `/new` · `[EXCEPTION]` Artistic-intent override.

---

## 1. Era-Authentic Register & Anti-Anachronism (`MQM Temporal Effect` — `[HARD]`)

- **`[HARD]` Zero Unintentional Modern Anachronisms in Native Historical Speech:**
  - Historical officials, generals, nobles, and villagers MUST NOT speak in 21st-century corporate/internet jargon (*"optimize the workflow"*, *"PR strategy"*, *"supply-chain synergy"*, *"OK"*, *"vibe"*). Render tactical, political, and daily thoughts in period-credible vocabulary.
- **`[DEFAULT]` Differentiate Four Distinct Historical Registers:**
  1. **Court Edicts, Memorials & Diplomacy:** Formal, ceremonial, terse, rank-conscious.
  2. **Command Tent & Battlefield Orders:** Crisp, urgent, unambiguous tactical language.
  3. **Noble Household / Palace Intrigue:** Veiled, courteous on the surface, razor-sharp in implication (*iron fist in a velvet glove*).
  4. **Camp Soldiers, Artisans & Village Farming:** Grounded, practical, earthy, colorful folk idioms — do NOT force imperial-court diction onto peasant farmers!
- **`[EXCEPTION]` Time-Travel / Tech-Uplift Contrast:** If the protagonist is a modern transmigrator introducing metallurgy, chemistry, logistics, or constitutional reform into a historical era, **preserve the deliberate contrast** between their modern internal thinking/scientific terminology and the period vocabulary they use when explaining it to historical locals!

---

## 2. Ranks, Titles, Kinship Legitimacy & Military Structure (`[HARD]`)

- **`[HARD]` Lock Period-Accurate Offices & Peerage in `MASTER_GLOSSARY.json`:**
  - Verify era-specific civil offices, military ranks, noble peerage ladders (`Duke / Marquess / Count / Viscount / Baron` or dynasty-specific offices), harem/consort tiers, and legitimate-vs-concubine status (`primary wife / consort / concubine / legitimate heir / illegitimate child`).
  - **NEVER mix institutions from different dynasties or centuries** unless the author explicitly built an alternate-history composite!
  - In T–V/honorific-capable target languages (`de` `Ihr`, `it` `Voi`, `ko` `하오체/하십시오체`, `vi` `Trẫm/Thần/Hạ quan/Mạt tướng/Bản cung/Thần thiếp`, `th` `ราชาศัพท์`, `ja` `余/某/殿`), enforce strict rank asymmetry (`A -> B` ≠ `B -> A`) — a single misranked pronoun breaks court hierarchy!
- **Courtesy Names vs Given Names & Era Names:** Respect naming taboos (addressing peers by courtesy name `字`, superiors by title, subordinates/enemies by bare given name); do NOT "correct" fictionalized historical dates or timelines in body prose!

---

## 3. Historical Units, Troop Counts & Technical/Industrial Accuracy (`[HARD]`)

- **`[HARD]` Preserve Historical Measures Without Absurd SI Precision:** Keep traditional units (`league`, `li`/`ri`, `chi/zhang`, `dan/koku` grain salary, `tael/liang`, `guan/wen`, `watch/shichen`) consistent across batches; do NOT turn *"ten li away"* into *"5.002 kilometers away"*, and remember **Chinese `里` (~0.5 km) ≠ Japanese `里` (~3.93 km) ≠ English `mile` (~1.61 km)**!
- **`[HARD]` Troop Counts & Treasury Figures:** Audit every `万/億/억` figure rigorously (`十万大军` = `100,000 troops`, `一亿两` = `100 million taels`, NEVER 1 billion!).
- **`[HARD]` Scientific & Industrial Precision (Tech-Uplift Mixin):** Verify real chemical compounds, metallurgical terms, and weapon mechanics at `W2` (`saltpeter/potassium nitrate`, `pig iron` vs `wrought iron` vs `steel`, `blast furnace`, `coke`, `matchlock` vs `flintlock`, `rifling`, `smoothbore cannon`) — AI routinely mistranslates `生铁` (pig iron) as *"raw/living iron"* or `石` (grain measure) as *"stones"*!

---

## 4. Recurring Genre Failure Families & Counter-Examples

1. **Household / Court Title Catastrophes:** Translating palace eunuch vs father-in-law (`公公`), senior stewardess/wet-nurse (`妈妈/嬷嬷` -> *"mom"*!), or `Madam` vs common `married woman` (`夫人` vs `妇人`) blindly.
2. **Flattening Veiled Court Insults Into Plain Compliments:** Palace intrigue relies on backhanded politeness; preserve the sting and indirectness without adding explicit glosses.
3. **Mistranslating Night Watches & Traditional Hours:** `三更` = the 3rd watch (~11 PM–1 AM), NOT *"3:00 AM"*; `一个时辰` = `2 hours`, NOT `1 hour`!
4. **Counter-Example (`[EXCEPTION]`):** In rustic historical farming/village comedy (*điền văn*), keep peasant arguments salty, concrete, and lively — over-polishing village squabbles into stiff palace elegance kills the warmth of the genre!
5. **Ambiguous Case:** Historical fictionalized ranks where no 1:1 target equivalent exists — pick ONE clear, transparent equivalent (or concise romanized title + gloss outside prose) and lock it in `MASTER_GLOSSARY.json` across all chapters.

---

## 5. Concrete 3D Interaction Patterns (`Source × Target × Historical`)

| Same Source Motif | Target A Rendering | Target B Rendering | Why the 3D Interaction Matters |
|---|---|---|---|
| `zh` court address (`本宫 / 臣妾 / 末将`) | `vi`: exact Sino-Vietnamese court hierarchy (`Bản cung / Thần thiếp / Mạt tướng`) | `fr` / `it` / `de`: `Votre Majesté`, `Voi`, `Ihr` + `passé simple` / `passato remoto` / `Präteritum` | Target literary past tense + reverential 2nd person carries court gravity without unreadable literalisms. |
| `zh` `十万大军` / `三千石粮` | `th`: `กองทัพหนึ่งแสนนาย` (native `แสน`!) | `hi`: `एक लाख सैनिक` (native `लाख`!) | Exact native magnitude mapping avoids `10×` errors and reads effortlessly. |
| `ja` `十里` vs `zh` `十里` | `ja` source ≈ `39 km` (Japanese *ri*) | `zh` source ≈ `5 km` (Chinese *li*) | Identical Hanzi `里` has an `8×` physical distance difference depending on Source Language! |

---

## 6. Verification Checklist (`W2` / `W4`)

- [ ] Civil/military/court/noble ranks, peerage tiers, and courtesy-name etiquette 100% consistent and era-accurate.
- [ ] `0` accidental modern corporate buzzwords in native historical dialogue; transmigrator tech-uplift contrast preserved intentionally (`[EXCEPTION]`).
- [ ] `0` errors on historical units (`石` grain, `时辰` 2h, `三更`, `里` by source language), troop counts (`万/亿`), and metallurgy/chemistry terms.
- [ ] Court/household politeness registers and veiled subtext intact without losing peasant/camp contrast.
