# Target Language Style Guide — French (`fr`)

> **Authorities:** *Lexique des règles typographiques en usage à l'Imprimerie nationale*, Académie française, University of Geneva FRAMO editorial norms (`Normes rédactionnelles`), and Unicode CLDR `fr`.
> **Rule Tiers:** `[HARD]` Mandatory invariant · `[DEFAULT]` High-confidence baseline · `[STYLE_OPTION]` Lock once at `NEW` · `[EXCEPTION]` Artistic-intent override.

---

## 1. French Typography: Non-Breaking Spaces & Guillemets (`[HARD]` Imprimerie Nationale!)

French typography has strict non-breaking spacing (`espace insécable`) rules that naive English-centric linters break (`allow_nbsp: true` and `allow_space_before_exclamation_question: true` MUST remain enabled!):
- **Double Punctuation (`; : ! ?`) & Guillemets (`« »`) (`[HARD]`):**
  - Place a **non-breaking space (`\u00A0` or narrow NBSP `\u202F`)** **AFTER `«`** and **BEFORE `»`, `;`, `:`, `!`, `?`** (`«\u00A0Attends\u00A0! Où vas-tu\u00A0?\u00A0»`, `Il répondit\u00A0:`).
  - **NO space** before `,`, `.`, or `…`!
  - *(Note: `fr-CA` Quebec convention omits space before `; ! ?` while keeping it before `:` and inside `« »` — lock `fr-FR` vs `fr-CA` once at `NEW`!)*
- **French Literary Dialogue Format (`[STYLE_OPTION]`):**
  - *Classic print:* Open dialogue block with `«\u00A0`, mark each speaker change with an em-dash `—\u00A0` (no closing `»` until the conversation ends: `«\u00A0Tu viens\u00A0?` / `—\u00A0Oui, tout de suite.\u00A0»`).
  - *Modern / Webnovel alternative:* Individual `«\u00A0...\u00A0»` per spoken turn OR standalone `—\u00A0` per turn. Lock ONE style at `NEW`!
  - **Incises (Speech tags):** Comma + lowercase verb + inverted subject (`«\u00A0Ne bouge pas,\u00A0» murmura-t-il.` or `—\u00A0Ne bouge pas, murmura-t-il.`).
- **Mandatory Accented Capitals (`[HARD]`):** Always keep diacritics on uppercase letters (`É`, `È`, `Ê`, `À`, `Ç`, `Œ`, `Æ` — `Épilogue`, `À l'aube`, `Ça suffit`, NEVER `Epilogue` or `A l'aube`!).
- **Ligatures `œ` / `æ`:** Always use proper ligatures (`cœur`, `sœur`, `œil`, `œuvre`, `vœu`, NOT `coeur` or `oeil`!).

---

## 2. Pronouns (`tu / vous`), Narrative Tense Lock (`passé simple`) & Inflection (`[HARD]`)

- **Directed `tu` / `vous` Matrix (`[HARD]`):** Lock every character pair (`A -> B` ≠ `B -> A`) in `CAST_RELATIONS.json` — **tutoiement (`tu`)** vs **vouvoiement (`vous`)** carries immense emotional and social weight in French! Compare the same direction across scenes. A formal request and a private invitation can both use `vous` (« Pourriez-vous patienter ? » then « Vous venez ? »). Dropping from `vous` to `tu` (`passer au tutoiement`) is a major narrative milestone that MUST be preserved accurately.
- **`[STYLE_OPTION]` Narrative Past Tense Lock (CRITICAL French Literary Choice!):**
  - **`passé simple` + `imparfait`** (`Il ouvrit la porte. La pluie tombait.`): One standard literary option for third-person novels, fantasy, xianxia, historical, and literary fiction.
  - **`passé composé` + `imparfait`** (`J'ai ouvert la porte.`) or **literary present (`présent de narration`)**: Equally valid literary options for contemporary first-person urban/YA/light novels or immediate suspense voices.
  - `[HARD]` Lock ONE narrative tense system at `NEW` and **NEVER drift randomly between `passé simple` and `passé composé` inside narration**; reviewers and benchmarks MUST accept whichever narrative tense system is locked for the book!
- **Gender & Past-Participle Agreement (`[HARD]`):** Verify character gender in `Cast Gender Block` for adjective, noun, and `être`/direct-object participle agreement (`elle s'est arrêtée`, `les runes qu'il avait tracées`).
- **Anti-Repetition Stylistics (`Éviter les répétitions`):** French literary prose is **much stricter about lexical repetition** than English (`"he said... he said... he said"` repeated 5 times reads clumsily in French -> vary speech verbs naturally: `répondit-il`, `murmura-t-elle`, `reprit-il`, `lança-t-il` — while keeping `dit-il` unobtrusive!).

---

## 3. Numbers, Scale & Proper Nouns (`[HARD]`)

- **`[HARD]` Numeric Magnitudes (Long Scale `billion = 10^12`!):**
  - `一万 / 1万 / 1만` = **`dix mille` (`10\u00A0000`)** (French uses NBSP for thousands, comma `,` for decimals: `10\u00A0000`, `2,5`).
  - **`一亿 / 1億 / 1억` = `cent millions` (`100 millions`)** — NEVER `un milliard` (`10^9`, `10×` error!)!
  - `十亿` / `1 billion` (`en`) = **`un milliard`** (`10^9`; French `billion` = `10^12`!).
- **Capitalization:** Lowercase days, months, nationalities as adjectives, and titles (`l'empereur Li`, `maître Lin`, `chapitre 3`, `lundi`, `janvier`, `une épée chinoise` — NOT Title Case!).

---

## 4. French AI-TL Failure Catalog (`* -> fr`)

| # | Failure Mode | Source Trigger | Bad AI Output | Natural Literary `fr` |
|---|---|---|---|---|
| 1 | **Missing NBSP & Straight Quotes (`[HARD]`)** | Dialogue with `?` / `!` | `"Vraiment? C'est impossible!" dit-il.` | `«\u00A0Vraiment\u00A0? C'est impossible\u00A0!\u00A0» dit-il.` |
| 2 | **Tense Ping-Pong (`passé simple` ↔ `passé composé`)** | Single third-person narrative paragraph | `Il tira son épée et il a frappé le démon.` | `Il tira son épée et frappa le démon.` |
| 3 | **`亿 -> milliard` `10×` Error (`[HARD]`)** | `zh`: `三亿灵石` | `trois milliards de pierres spirituelles` | `trois cents millions de pierres spirituelles` |
| 4 | **Anglicism False Friends (`actuellement / réaliser / supporter / sensible`)** | `en`: *"Actually, he couldn't stand the sensible plan."* | `Actuellement, il ne pouvait pas supporter le plan sensible.` | `En fait, il ne pouvait tolérer ce plan sensé.` |
| 5 | **Missing Ligature & Accented Cap** | Sentence start with `A` / `coeur` | `A ce moment, son coeur battit.` | `À ce moment, son cœur battit.` |

- **Counter-Example (`[EXCEPTION]`):** Inside **spoken dialogue**, characters ALWAYS use `passé composé` (`«\u00A0Je l'ai vu hier\u00A0!\u00A0»`), NEVER `passé simple` (`«\u00A0Je le vis hier\u00A0»` sounds absurdly archaic unless imitating a 17th-century noble!) — even when narration is locked to `passé simple`!
- **Ambiguous Case:** English progressive (`"He was standing by the window"`) -> French `imparfait` (`Il se tenait près de la fenêtre`), NOT mechanical `Il était en train de se tenir`!

---

## 5. Source-Specific Pitfalls (`Source × fr × Genre`)

- **From `zh`:** Guard `1亿 -> cent millions` (NEVER `milliard`), `1万 -> dix mille`; convert stacked `的` modifiers into smooth post-nominal French phrases; lock `passé simple` for xianxia/historical narration vs `passé composé` in dialogue; render `祂` with elevated `Il` / `Sa Divinité`.
- **From `ja`:** Convey `役割語` and `敬語` via `tu/vous`, diction level (`soutenu / courant / familier`), and dialogue cadence; preserve dual-meaning ruby twists; decode *wasei-eigo* (`マンション` = immeuble / appartement, NOT manoir!).
- **From `ko`:** Separate `'...'` thoughts (*italics*) from `«\u00A0...\u00A0»`/`—\u00A0` speech; convey `반말 <-> 존댓말` through wording, titles and rhythm, changing `tu/vous` when the relationship or scene supports it; guard `1억 -> cent millions`; watch Murim consistency (`Secte du Mont Hua`, `Culte Démoniaque`).
- **From `en`:** Eliminate Anglicisms (`actuellement`, `éventuellement`, `définitivement`, `sensible`, `supporter`, `demander une question` -> `poser une question`); vary repetitive `"said"`; drop possessive pronouns on body parts (`il leva sa main` -> `il leva la main`); map `1 billion -> un milliard` (NEVER `un billion`!).

---

## 6. Target Verification Checklist (`W4`)

- [ ] Non-breaking spaces (`\u00A0` / `\u202F`) before `; : ! ? »` and after `«` (`fr-FR`); `0` straight `"..."` quotes; proper accented capitals (`É/À/Ç`) and ligatures (`œ/æ`).
- [ ] Narrative tense (`passé simple` vs `passé composé`) 100% consistent in narration, while dialogue stays natural `passé composé`.
- [ ] Directed `tu / vous` pairs and shifts honored; `0` `亿/억 -> milliard` or `billion -> billion` errors.
- [ ] Anglicisms (`actuellement`, `sa main`, repetitive `dit-il`) cleaned; gender/participle agreement matches `Cast Gender Block`.
