# Target Language Style Guide — Spanish (`es`)

> **Authorities:** Real Academia Española (RAE) *Ortografía de la lengua española* & *Diccionario panhispánico de dudas* (2nd ed.), American Translators Association (ATA) Spanish Style Guide, and Unicode CLDR `es`/`es-419`.
> **Rule Tiers:** `[HARD]` Mandatory invariant · `[DEFAULT]` High-confidence baseline · `[STYLE_OPTION]` Lock once at `/new` · `[EXCEPTION]` Artistic-intent override.

---

## 1. Regional Variant Lock (`es-419` vs `es-ES` — `[STYLE_OPTION]`)

Lock ONE Spanish regional variant at `/new` — mixing Iberian and Latin American forms within the same novel immediately jars native readers:
- **`es-419` (Neutral Latin American Spanish — widest global webnovel audience):** Plural 2nd person **`ustedes`** (both formal & informal), `tú` (neutral LatAm; avoid `vos` unless locking `es-AR` Rioplatense specifically), lexicon (`celular`, `computadora`, `auto`, `agarrar`, `piso`, `enojado`). Quotation preference for nested quotes often favors `“...”` (or `«...»`).
- **`es-ES` (Peninsular / Castilian Spanish):** Plural informal **`vosotros`** (`vosotros sabéis`, `vuestro`) vs formal `ustedes`, lexicon (`móvil`, `ordenador`, `coche`, `coger` — **NOTE:** avoid `coger` in `es-419` due to vulgar slang meaning!), `enfadado`. Primary print quotes: angular `«...»`.

---

## 2. RAE Dialogue Typography (`Raya` `—`, `¿...?`, `¡...!` — `[HARD]`)

Spanish literary publishing follows exact **RAE *raya* (`—`, U+2014)** rules — NEVER substitute short hyphens `-` and NEVER insert a space after the opening *raya*:
- **Opening *raya*:** Attached directly to the first word (`—No te muevas.`, NOT `— No te muevas.` or `-No te muevas.`).
- **Speech-verb tags (*verbo de habla*: `dijo`, `preguntó`, `susurró`, `respondió`):** Start **lowercase**, NO period before the interrupting *raya*; closing period/comma goes **AFTER** the closing *raya*:
  - End tag: `—No te muevas —susurró Mia.`
  - Mid-sentence tag (same sentence continues): `—Ya voy —dijo Clay—, pero espérame.`
  - Mid-sentence tag (new sentence follows): `—Ya voy —dijo Clay—. Espérame.`
  - Question/exclamation/ellipsis stay **inside** before the tag: `—¿Vienes? —preguntó Mia.`
- **Action beats (*acción*, non-speech verb: `sonrió`, `cerró la puerta`):** Dialogue ends with a period, action beat starts **uppercase**:
  - `—No te muevas. —Mia se agachó junto a la grieta.`
- **Mandatory Paired `¿...?` and `¡...!` (`[HARD]`):** Every interrogative and exclamatory sentence MUST carry its opening inverted `¿` or `¡` (AI models trained on English frequently drop `¿` / `¡`!).
- **Quotes in Narration & Thoughts:** RAE hierarchy `«...»` -> `“...”` -> `‘...’`; internal thoughts use *italics* or `«...»` (never mix randomly with dialogue *rayas*).

---

## 3. Pronouns (`tú / usted / vos`), Pro-Drop Subject Economy & Gender Inflection

- **T–V Social Matrix (`[HARD]`):** Lock `tú` (intimate, peers, younger, enemies) vs `usted` (elders, nobles, superiors, polite distance) per directed pair (`A -> B` ≠ `B -> A`) — in archaic fantasy/historical (`es-ES` / classical), `vos` (archaic singular reverential: `vos sabéis`, `vuestra merced`) is a `[STYLE_OPTION]` for royalty/knights!
- **Subject Pronoun Economy (`[DEFAULT]`):** Spanish verbs conjugate for person and number; **drop redundant subject pronouns** (`él`, `ella`, `yo`, `tú`, `ellos`) unless emphasizing contrast or resolving ambiguity! (Overusing `Él caminó... Él miró... Él dijo...` is the #1 fingerprint of English-to-Spanish AI translationese!)
- **Mandatory Grammatical Gender & Adjective Agreement (`[HARD]`):** Nouns, articles, adjectives, and past participles agree in gender and number (`el discípulo herido` vs `la discípula herida`). Always verify character gender from `Cast Gender Block`!

---

## 4. The `Billón` Trap (`10^12` vs `10^9`) & Proper Nouns (`[HARD]`)

- **`[HARD]` DOUBLE MAGNITUDE TRAP IN SPANISH:**
  - Spanish uses the **long scale**: **`1 billón` = `10^12` (ONE TRILLION!)**, NOT `10^9`!
  - **`10^9` (English `1 billion` / `十亿` / `10억`) MUST be translated as `mil millones`!**
  - **`10^8` (`一亿` / `1億` / `1억`) MUST be translated as `cien millones`!** (Translating `一亿` as `un billón` is a **10,000× error**!! Translating `一亿` as `mil millones` is a `10×` error!)
  - **`10^4` (`一万` / `1만`) = `diez mil` (`10 000`).**
- **Proper Nouns:** Keep Pinyin (`zh`), Hepburn (`ja`), Revised Romanization (`ko`), and English names (`en`), localizing titles/sects (`Etapa del Núcleo Dorado`, `Secta del Monte Hua`). Note Spanish capitalization: titles before names are lowercase (`el emperador Li`, `el maestro Lin`, `el capítulo 3`, `lunes`, `enero`, `chino` — **do NOT copy English Title Case!**).

---

## 5. Spanish AI-TL Failure Catalog (`* -> es`)

| # | Failure Mode | Source Trigger | Bad AI Output | Natural RAE-Compliant `es` |
|---|---|---|---|---|
| 1 | **Wrong `raya` Spacing & Period Placement** | Any dialogue tag | `— Ya voy. — Dijo Clay.` | `—Ya voy —dijo Clay.` |
| 2 | **`billón` = `10^12` Catastrophe (`[HARD]`)** | `zh`: `三亿灵石` / `en`: `three billion credits` | `tres billones de piedras` (`3×10^12`!) | `trescientos millones de piedras espirituales` (`zh`) / `tres mil millones de créditos` (`en`)! |
| 3 | **Missing `¿` / `¡` & Subject Pronoun Spam** | `en`: *"He smiled. 'Did you think he would come?'"* | `Él sonrió. "Pensaste que él vendría?"` | `Sonrió. —¿Pensaste que vendría?` |
| 4 | **False Friends (`actualmente / realizar / bizarro / soportar`)** | `en`: *"Actually, he realized how bizarre it was."* | `Actualmente, él realizó cuán bizarro era.` (`actualmente`=currently, `bizarro`=gallant/brave in traditional RAE!) | `En realidad, se dio cuenta de lo extraño que era.` |
| 5 | **English Title-Case & Possessive Overuse** | `en`: *"He put his hand in his pocket."* | `Él metió su mano en su bolsillo.` | `Metió la mano en el bolsillo.` (Spanish uses definite articles for body parts!) |

- **Counter-Example (`[EXCEPTION]`):** When an author explicitly requests webnovel quote style `"..."` instead of RAE *raya* (`dialogue_quote_style: "double_quotes"`), respect the Operator's locked choice rather than forcing `—`!
- **Ambiguous Case:** `coger` (completely neutral *"to take/grab"* in `es-ES`, vulgar sexual slang in much of `es-419`) -> ALWAYS use `tomar / agarrar` in `es-419`!

---

## 6. Source-Specific Pitfalls (`Source × es × Genre`)

- **From `zh`:** Guard `一亿 -> cien millones` (NEVER `billón` or `mil millones`), `一万 -> diez mil`; check `Cast Gender Block` before choosing masculine/feminine articles and adjectives (`el/la`, `-o/-a`); turn stacked `的` modifiers into clean post-nominal Spanish clauses; map `祂` to `Él` (capitalized reverential) or `Su Divinidad`.
- **From `ja`:** Render `役割語` and `敬語` via `tú/usted` (or archaic `vos` in fantasy) and rich Spanish verb/diction choices; preserve dual-meaning ruby; break long tagless `「...」` chains with clear action beats (`—... —dijo...`) only where speaker turns would otherwise blur.
- **From `ko`:** Separate `'...'` thoughts (*italics* or `«...»`) from `—` spoken dialogue; guard `1억 -> cien millones`; handle Murim Hanja terms cleanly without English relay errors (`Secta del Monte Hua`, `Culto Demoníaco`).
- **From `en`:** Drop redundant `él/ella/yo` subjects and `su` possessives on body parts (`su mano -> la mano`); convert `1 billion -> mil millones` (NEVER `un billón`!); fix English false friends (`actually`, `realize`, `eventually`, `sensible`, `embarrassed`); lowercase days, months, nationalities, and titles (`el duque`, `el señor`).

---

## 7. Target Verification Checklist (`W4`)

- [ ] `es-419` (`ustedes`, no `coger`) vs `es-ES` (`vosotros`) 100% consistent across batch.
- [ ] RAE `—` *raya* spacing, lowercase speech verbs vs uppercase action beats, and paired `¿...?` / `¡...!` verified `0` errors.
- [ ] `0` `billón` (`10^12`) errors on `亿/억` (`cien millones`) or `billion` (`mil millones`).
- [ ] Redundant `él/ella/su` English calques stripped; grammatical gender matches `Cast Gender Block` 100%.
- [ ] No English Title Case on days, months, nationalities, or rank titles (`el capítulo`, `el capitán`).
