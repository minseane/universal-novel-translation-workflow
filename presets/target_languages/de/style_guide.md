# Target Language Style Guide — German (`de`)

> **Authorities:** *Duden — Die deutsche Rechtschreibung*, *Amtliches Regelwerk der deutschen Rechtschreibung* (Rat für deutsche Rechtschreibung), Unicode CLDR `de` (specifically UTS #35 note on `U+201C` as `<quotationEnd>`!), and German literary translation editorial standards.
> **Rule Tiers:** `[HARD]` Mandatory invariant · `[DEFAULT]` High-confidence baseline · `[STYLE_OPTION]` Lock once at `NEW` · `[EXCEPTION]` Artistic-intent override.

---

## 1. Regional Variant (`ß` vs `ss`), Noun Capitalization & Duden Typography (`[HARD]`)

- **`[STYLE_OPTION]` Regional Variant Lock:**
  - **`de-DE` / `de-AT`:** Retain `ß` (*Eszett*) after long vowels and diphthongs (`Straße`, `groß`, `weiß`, `schließen`), `ss` after short vowels (`Fluss`, `Schloss`, `müssen`).
  - **`de-CH` (Swiss Standard German):** Replace ALL `ß` with `ss` (`Strasse`, `gross`, `weiss`); outward guillemets `«...»` without spaces.
- **`[HARD]` ALL German Nouns Are Capitalized (`Großschreibung`):** Every noun and nominalized verb/adjective (`das Schwert`, `der Meister`, `das Kämpfen`, `etwas Gutes`) MUST be capitalized anywhere in a sentence! (`lowercase_prefix_mid_sentence: false` is MANDATORY so radar never flags valid German nouns!).
- **`[HARD]` German Dialogue Quotation Marks (CLDR / Duden):**
  - Standard German quotes: **low-99 opening `„` (U+201E) + high-66 closing `“` (U+201C)** (`„Komm her“, sagte er.`, nested `‚...‘`). Note that `“` (U+201C) is the **CLOSING** quote in German (opposite of English!) — never pair `„` with `”`!
  - Literary print book alternative (`[STYLE_OPTION]`): **inward-pointing guillemets `»...«`** (`»Komm her«, sagte er.`, nested `›...‹` — opposite direction of French `«...»`!).
  - **Duden Speech-Tag Comma Rule (`[HARD]`):** When a statement is followed by a speech tag, **drop the period inside the quote and place the comma OUTSIDE the closing quote** (`„Ich komme gleich“, sagte er.`, NOT `„Ich komme gleich,“ sagte er.`!). Keep `?` and `!` inside, still followed by a comma outside (`„Kommst du?“, fragte er.`).
- **Compounds (`Zusammenschreibung`):** German forms **closed single-word compounds** (`Drachenschwert`, `Geisteskraft`, `Schwertmeister`, NOT English space-split *Deppenleerzeichen* `Drachen Schwert`!). Use hyphens only for clarity with foreign/proper elements (`Qi-Fluss`, `S-Rang-Jäger`).

---

## 2. Three-Tier Addressing (`du / Sie / Ihr`), 4 Cases & Literary `Präteritum` (`[HARD]`)

- **3-Tier Social Pronoun Matrix (`A -> B` ≠ `B -> A`):**
  1. **`du`** (lowercase in narration & dialogue): peers, friends, family, juniors, enemies, inner voice.
  2. **`Sie`** (ALWAYS capitalized, 3rd-person plural verb: `Sie wissen`, `Ihr Schwert`): modern formal distance, strangers, workplace/police superiors.
  3. **`Ihr`** (ALWAYS capitalized, 2nd-person plural verb: **`Ihr wisst`, `Euer Schwert`, `Euch`**): **`[STYLE_OPTION]` Standard German register for historical, medieval fantasy, xianxia, and court nobility!** (Using modern corporate `Sie` in an ancient martial sect sounds hilariously jarring to German readers!)
- **4-Case Inflection & Grammatical Gender (`inflected: true`):** Nominative, Genitive, Dative, Accusative inflect articles, adjectives, and masculine weak nouns (`der Meister / des Meisters / dem Meister / den Meister`). Check agreement early. Record gender only when supported. Preserve intended ambiguity (`der Schüler` vs `die Schülerin`).
- **Narrative Tense Lock:** Standard German novel narration uses **`Präteritum`** (`Er öffnete die Tür und sah hinab.`), while **spoken dialogue uses `Perfekt`** (`„Ich habe ihn gestern gesehen!“`, reserving `Präteritum` in speech for `war`, `hatte`, modal verbs `konnte/wollte/musste`).

---

## 3. Numbers, Long Scale (`Billion = 10^12`) & Proper Nouns (`[HARD]`)

- **`[HARD]` Numeric Magnitudes (Long Scale!):**
  - `一万 / 1万 / 1만` = **`zehntausend` (`10.000`)** (dot `.` for thousands, comma `,` for decimals: `10.000`, `2,5`).
  - **`一亿 / 1億 / 1억` = `hundert Millionen` (`100 Millionen`)** — NEVER `eine Milliarde` (`10^9`, `10×` error!) and NEVER `eine Billion` (`10^12`, `10,000×` error!)!
  - `十亿` / `1 billion` (`en`) = **`eine Milliarde`** (NEVER `eine Billion`!).
- **Proper Nouns:** Keep Pinyin (`zh`), Hepburn (`ja`), Revised Romanization (`ko`), and English names (`en`), forming idiomatic German compounds for sects, realms, and skills (`Goldkern-Stufe`, `Schwertsekte vom Berg Hua`, `Dämonenkult`).

---

## 4. German AI-TL Failure Catalog (`* -> de`)

| # | Failure Mode | Source Trigger | Bad AI Output | Natural Duden `de` |
|---|---|---|---|---|
| 1 | **English Quotes & Comma Inside Quote (`[HARD]`)** | Dialogue tag | `"Ich gehe schon," sagte er.` | `„Ich gehe schon“, sagte er.` |
| 2 | **Corporate `Sie` in Ancient/Fantasy Court** | `zh` elder/disciple or medieval knight | `„Entschuldigen Sie, Herr Meister.“` | `„Verzeiht, Meister.“` (`Ihr`-Form!) |
| 3 | **`Deppenleerzeichen` (Broken Compounds)** | `en`: *"Spirit Stone Mine"* / *"Shadow Blade"* | `Geist Stein Mine` / `Schatten Klinge` | `Geistersteinmine` / `Schattenklinge` |
| 4 | **`亿 -> Milliarde` / `billion -> Billion` (`[HARD]`)** | `zh`: `三亿` / `en`: `three billion` | `drei Milliarden` / `drei Billionen` | `dreihundert Millionen` (`zh`) / `drei Milliarden` (`en`) |
| 5 | **English False Friends (`bekommen / aktuell / realisieren / Gift / sensibel`)** | `en`: *"He became angry and realized the poison was real."* | `Er bekam wütend und realisierte, dass das Gift aktuell war.` (`bekommen`=receive, `aktuell`=current!) | `Er wurde wütend und begriff, dass das Gift echt war.` |
| 6 | **Drop of Modal Particles (`doch / mal / halt / eben / ja`)** | Spoken dialogue | Stiff robotic dialogue lacking natural German cadence | Integrate natural German modal particles (`„Komm schon!“`, `„Das weißt du doch!“`, `„Mach mal halblang.“`) in casual dialogue! |

- **Counter-Example (`[EXCEPTION]`):** In **modern German urban fiction / detective stories**, `Sie` IS mandatory for formal adult distance — do NOT use archaic `Ihr` in a 21st-century Tokyo or Beijing office!
- **Ambiguous Case:** `ihr` (lowercase = *her / their / plural you*) vs `Ihr` (capitalized = *formal your* OR *archaic reverential You*) — audit capitalization carefully on every occurrence so reverence vs possessive is never blurred!

---

## 5. Source-Specific Pitfalls (`Source × de × Genre`)

- **From `zh`:** Guard `1亿 -> hundert Millionen` (NEVER `Milliarde`); use `Ihr`-Form for xianxia/historical elders & monarchs; fuse compound martial/cultivation terms cleanly (`Schwert-Qi`, `Goldkern-Stufe`); render `祂` with elevated diction (`Er` / `Seine Göttlichkeit`).
- **From `ja`:** Map `役割語` and `敬語` onto `du / Sie / Ihr` + rich German modal particles (`doch, mal, bloß, wohl`); preserve dual-meaning ruby twists; decode *wasei-eigo* (`マンション` = Wohnblock / Apartment, NOT Villa!).
- **From `ko`:** Separate `'...'` thoughts (*italics* or `‚...‘`) from `„...“` spoken dialogue; guard `1억 -> hundert Millionen`; map `반말/존댓말/하오체` onto `du / Sie / Ihr`.
- **From `en`:** Fix English false friends (`become -> werden`, `actually -> eigentlich`, `realize -> begreifen/merken`, `eventually -> schließlich`, `sensible -> vernünftig`, `billion -> Milliarde`); enforce German V2 word order & verb-final subordinate clauses (`weil er das Schwert zog`); close compound nouns cleanly; keep `Präteritum` in narration and `Perfekt` in spoken dialogue.

---

## 6. Target Verification Checklist (`W4`)

- [ ] `de-DE/AT` (`ß`) vs `de-CH` (`ss`), quote marks (`„...“` or `»...«`), and Duden comma-outside-quote (`“, sagte er.`) verified `100%`.
- [ ] ALL German nouns capitalized; compound nouns properly joined (`0` *Deppenleerzeichen*).
- [ ] `du / Sie / Ihr` tiers match genre & directed character pairs (`0` modern `Sie` in ancient xianxia, `0` archaic `Ihr` in modern office).
- [ ] `0` `亿/억 -> Milliarde` or `billion -> Billion` errors; `0` `bekommen/aktuell/realisieren` false friends; `Präteritum` narration vs `Perfekt` dialogue consistent.
