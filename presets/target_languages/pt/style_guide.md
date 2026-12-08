# Target Language Style Guide — Portuguese (`pt`)

> **Authorities:** *Acordo Ortográfico da Língua Portuguesa* (1990), ABL (*Academia Brasileira de Letras*) / *Manual de Redação*, Brazilian & Lusophone literary translation norms (TradTerm USP / Aletria UFMG 2026), and Unicode CLDR `pt`/`pt-BR`.
> **Rule Tiers:** `[HARD]` Mandatory invariant · `[DEFAULT]` High-confidence baseline · `[STYLE_OPTION]` Lock once at `/new` · `[EXCEPTION]` Artistic-intent override.

---

## 1. Regional Variant Lock (`pt-BR` vs `pt-PT` — `[HARD]` Critical Divergences!)

Brazilian (`pt-BR` — dominant global webnovel market) and European Portuguese (`pt-PT`) diverge sharply in **syntax, pronoun placement, progressive verbs, lexicon, AND billion scale** — LOCK ONE at `/new` and never drift:

| Feature | `pt-BR` (Brazilian Portuguese) | `pt-PT` (European Portuguese) |
|---|---|---|
| **Progressive aspect** | Gerund: `estava correndo`, `estou pensando` | `a` + infinitive: `estava a correr`, `estou a pensar` |
| **Clitic placement (`próclise / ênclise`)** | Natural proclisis in dialogue & modern prose (`me disse`, `te vi`; formal narration still respects `Disse-me` at sentence start!) | Strong enclisis (`disse-me`, `vi-te`, `dá-me`) |
| **Default 2nd person** | `você` (universal neutral/intimate) + `o senhor / a senhora` (respectful) | `tu` (intimate/peers — 2nd-person conjugation `tu sabes`) + `você` (can sound blunt!) / `o senhor` |
| **`10^9` (1 billion)** | **`um bilhão`** (short scale!) | **`mil milhões`** (`um bilião` = `10^12` long scale!) |
| **Everyday Lexicon** | `celular`, `trem`, `ônibus`, `tela`, `garoto`, `xícara` | `telemóvel`, `comboio`, `autocarro`, `ecrã`, `rapaz`, `chávena` |

---

## 2. Dialogue Typography (`Travessão` `—` vs Quotes)

- **`[STYLE_OPTION]` Standard Literary `Travessão` (`—`, U+2014):**
  - Unlike Spanish RAE, Brazilian/Portuguese print typography typically places a **space after the opening travessão**: `— Não se mexa — sussurrou ele.` (or closed `—Não se mexa` in select editions — lock ONE spacing rule at `/new`!).
  - Speech verb after interrupting travessão stays **lowercase** (`— Já vou — disse ela —, mas espere um pouco.`); non-speech action beat ends dialogue with a period and starts **uppercase** (`— Já vou. — Ela pegou a espada.`).
  - Webnovel alternative: `"..."` (`“...”`) — acceptable if explicitly locked at `/new`.
  - Unspoken internal thoughts: *italics* or `“...”` (distinct from spoken `—`).
- **Capitalization:** Lowercase months, days of the week, nationalities, and titles (`o imperador`, `o mestre Lin`, `capítulo 5`, `segunda-feira`, `janeiro`).

---

## 3. Pronouns, Verb Tenses & Grammatical Gender (`[HARD]`)

- **Directed Address Matrix:** Lock `você` / `tu` / `o senhor / a senhora` / `Vossa Alteza / Vossa Majestade` / `Mestre / Sênior` per character pair. Watch **`tu` vs `você` verb consistency** in `pt-BR` literary prose (never mix `tu` with `teu` and `você` with `seu` carelessly inside the same sentence unless intentionally colloquial speech!).
- **Literary Narrative Tenses:** Distinguish `pretérito perfeito` (completed action: `ele abriu`), `pretérito imperfeito` (ongoing/background: `ele olhava`), and `pretérito mais-que-perfeito` (`tinha visto` / literary `vira` — use `tinha/havia + particípio` in brisk webnovels, reserving synthetic `vira/dissera` for elevated epic/historical register!).
- **Mandatory Gender & Number Inflection (`[HARD]`):** Articles, adjectives, and participles inflect strictly (`o cultivador ferido` vs `a cultivadora ferida`); always verify against `Cast Gender Block`.

---

## 4. Numbers, Scale Divergences & Proper Nouns (`[HARD]`)

- **`[HARD]` Numeric Magnitudes:**
  - `一万 / 1万 / 1만` = **`dez mil` (`10.000`)** (dot `.` for thousands, comma `,` for decimals in Portuguese!).
  - **`一亿 / 1億 / 1억` = `cem milhões` (`100 milhões`)** — NEVER `um bilhão` (`pt-BR` = 10× error!) and NEVER `um bilião` (`pt-PT` = 10,000× error!)!
  - `十亿` / `1 billion` (`en`) = **`um bilhão`** (`pt-BR`) OR **`mil milhões`** (`pt-PT`)!
- **Proper Nouns:** Keep Pinyin (`zh`), Hepburn (`ja`), Revised Romanization (`ko`), and English names (`en`), localizing cultivation realms, guilds, and techniques cleanly (`Estágio do Núcleo Dourado`, `Seita do Monte Hua`, `Caçador`).

---

## 5. Portuguese AI-TL Failure Catalog (`* -> pt`)

Grounded in LREC 2020 (`EN->pt-BR` MT error analysis) & Aletria UFMG 2026 literary AI studies:

| # | Failure Mode | Source Trigger | Bad AI Output | Natural Literary `pt-BR` |
|---|---|---|---|---|
| 1 | **Variant Mixing (`pt-BR` + `pt-PT`)** | Single chapter prose | *"Ele estava a correr com seu celular na mão."* | `pt-BR`: *"Ele estava correndo com o celular na mão."* / `pt-PT`: *"Estava a correr com o telemóvel na mão."* |
| 2 | **Subject & Possessive Overuse (Anglicism)** | `en`: *"He raised his hand and rubbed his eyes."* | *"Ele levantou a sua mão e esfregou os seus olhos."* | *"Levantou a mão e esfregou os olhos."* |
| 3 | **False Friends (`pretender / puxar / empurrar / atualmente / realizar`)** | `en`: *"He pushed the door and realized he wasn't alone."* | *"Ele puxou a porta e realizou que não estava sozinho."* (`puxar` = PULL, not push!!) | *"Empurrou a porta e percebeu que não estava sozinho."* |
| 4 | **`亿 -> bilhão` `10×` Error (`[HARD]`)** | `zh`: `两亿灵石` | *"dois bilhões de pedras espirituais"* | *"duzentos milhões de pedras espirituais"* |
| 5 | **Stiff Over-Formal `ênclise` in Casual Teen Dialogue (`pt-BR`)** | `en` teen: *"Tell me what happened!"* | *"Dize-me o que sucedeu!"* | *"Me conta o que aconteceu!"* (Or slightly polished: *"Conte-me o que aconteceu!"* in fantasy) |

- **Counter-Example (`[EXCEPTION]`):** In `pt-BR` historical/medieval/xianxia dialogue, formal `tu` (`vós` for archaic royalty) and `ênclise` (`Diga-me, discípulo`) ARE stylistically authentic — do NOT flatten medieval nobles into modern Brazilian street slang (`"Cara, me fala aí"`)!
- **Ambiguous Case:** `você` + `te` mixing in informal Brazilian speech (`"Eu já te disse que você..."`) — acceptable ONLY in natural colloquial `pt-BR` dialogue (`[STYLE_OPTION]`), NEVER in formal narration or `pt-PT`!

---

## 6. Source-Specific Pitfalls (`Source × pt × Genre`)

- **From `zh`:** Guard `1亿 -> cem milhões` (NEVER `bilhão/bilião`), `1万 -> dez mil`; check `Cast Gender Block` for gendered nouns/adjectives (`o/a`); convert stacked `的` modifiers into smooth relative/prepositional phrases; render `祂` with elevated diction (`Ele` capitalized when divine).
- **From `ja`:** Convey `役割語` and `敬語` via `você / o senhor / Mestre / Vossa Senhoria` and diction warmth vs coldness; keep dual-meaning ruby intact; decode *wasei-eigo* (`マンション` = apartamento, NOT mansão).
- **From `ko`:** Separate `'...'` thoughts (*italics*) from `—` dialogue; guard `1억 -> cem milhões`; maintain consistent Murim Hanja translations vs modern Hunter loanwords (`Caçador` or `Hunter` locked once).
- **From `en`:** Catch deadly Portuguese-English false friends (`push -> empurrar` vs `pull -> puxar`, `pretend -> fingir` vs `pretender -> intend`, `actually -> na verdade`, `realize -> perceber`, `parents -> pais` vs `parentes -> relatives`); trim `ele/ela/seu/sua` spam; map `1 billion -> um bilhão` (`pt-BR`) or `mil milhões` (`pt-PT`).

---

## 7. Target Verification Checklist (`W4`)

- [ ] `pt-BR` vs `pt-PT` 100% consistent across verbs (`estava fazendo` vs `estava a fazer`), clitics, lexicon, and `10^9` scale (`bilhão` vs `mil milhões`).
- [ ] `0` `亿/억 -> bilhão/bilião` errors; `0` `puxar/empurrar`, `pretender/fingir`, `realizar/perceber` false friends.
- [ ] Travessão (`—`) spacing and speech-verb lowercase vs action-beat uppercase consistent.
- [ ] Redundant `ele/ela/seu` calques trimmed; grammatical gender matches `Cast Gender Block` 100%.
- [ ] Literary tense consistency (`perfeito / imperfeito / mais-que-perfeito`) verified across narrative beats.
