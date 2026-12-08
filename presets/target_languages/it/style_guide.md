# Target Language Style Guide — Italian (`it`)

> **Authorities:** Accademia della Crusca, Italian literary publishing norms (*norme redazionali* — Mondadori / Einaudi / Garzanti conventions), and Unicode CLDR `it`.
> **Rule Tiers:** `[HARD]` Mandatory invariant · `[DEFAULT]` High-confidence baseline · `[STYLE_OPTION]` Lock once at `/new` · `[EXCEPTION]` Artistic-intent override.

---

## 1. Literary Dialogue Typography (`Caporali` `«...»` — NO NBSP! — `[HARD]`)

Unlike French, **Italian guillemets (`virgolette caporali «...»`) take NO spaces inside** (`«Non muoverti,» sussurrò lui.` or `«Non muoverti», sussurrò lui.` — lock comma inside/outside once at `/new`!):
- **`[STYLE_OPTION]` Dialogue Quote Styles:**
  - *Classic Italian print (default):* `«...»` (`«Vieni qui» disse lui.`), nested `“...”`, internal thoughts in *italics* or `“...”`.
  - *Alternative print:* Em-dash `— ` (`— Non muoverti — sussurrò lui.`).
  - *Webnovel alternative:* `"..."` (`“...”`).
- **Accents & Elision (`[HARD]`):**
  - Distinguish **grave vs acute accents** accurately: **`è`** (is — grave), **`é`** (`perché`, `poiché`, `né`, `sé` — acute!), **`È`** (uppercase grave `È vero`, NEVER `E'` with an apostrophe in polished prose!).
  - **`un` vs `un'`:** Masculine `un` takes NO apostrophe (`un amico`, `un errore`), feminine `un'` ALWAYS takes an apostrophe before a vowel (`un'amica`, `un'ombra`)!
  - **`qual è`:** NEVER write `qual'è` with an apostrophe (`[HARD]` classic Italian orthography error!).
- **Capitalization:** Lowercase days, months, nationalities, and titles (`l'imperatore Li`, `maestro Lin`, `capitolo 4`, `lunedì`, `gennaio`).

---

## 2. Three-Tier Addressing (`tu / Lei / Voi`) & Narrative Tense (`Passato Remoto` — `[HARD]`)

- **3-Tier Directed Pronoun Matrix (`A -> B` ≠ `B -> A`):**
  1. **`tu`:** Friends, family, peers, juniors, enemies, inner voice.
  2. **`Lei`** (capitalized in polite formal fiction; 3rd-person singular verb: `Lei sa`, `Le chiedo`, feminine participle agreement optional/traditional vs natural gender — lock once!): modern strangers, workplace superiors, formal adult distance.
  3. **`Voi`** (2nd-person plural verb: **`Voi sapete`, `Vostro`**, capitalized when reverential): **`[STYLE_OPTION]` Standard Italian literary register for historical, medieval fantasy, xianxia, and court nobility!** (Never use modern corporate `Lei` between ancient sect masters and kings!)
- **`[STYLE_OPTION]` Narrative Past Tense Lock (CRITICAL Italian Literary Choice!):**
  - **`Passato remoto` + `imperfetto`** (`Aprì la porta. La pioggia cadeva.`): Standard for third-person fiction, fantasy, xianxia, historical, and mystery novels.
  - **`Passato prossimo` + `imperfetto`** (`Ho aperto la porta.`): Natural for contemporary first-person urban/YA/confessional voices.
  - `[HARD]` Keep narrative tense 100% consistent in narration, while **spoken dialogue uses `passato prossimo`** (`«L'ho visto ieri!»`) in contemporary/general speech!
- **Pro-Drop Economy & Gender Agreement (`[HARD]`):** Drop redundant subject pronouns (`lui`, `lei`, `io`, `tu`, `loro`) whenever verb conjugation already makes the subject clear! Enforce strict masculine/feminine agreement on articles, adjectives, and `essere`/clitic past participles (`la discepola ferita`, `l'ha vista`).

---

## 3. Numbers, Long Scale (`Bilione = 10^12`) & Proper Nouns (`[HARD]`)

- **`[HARD]` Numeric Magnitudes:**
  - `一万 / 1万 / 1만` = **`diecimila` (`10.000`)** (dot `.` thousands, comma `,` decimals).
  - **`一亿 / 1億 / 1억` = `cento milioni` (`100 milioni`)** — NEVER `un miliardo` (`10^9`, `10×` error!) and NEVER `un bilione` (`10^12`, `10,000×` error!)!
  - `十亿` / `1 billion` (`en`) = **`un miliardo`** (NEVER `un bilione`!).
- **Proper Nouns:** Keep Pinyin (`zh`), Hepburn (`ja`), Revised Romanization (`ko`), and English names (`en`), localizing cultivation realms, sects, and ranks cleanly (`Stadio del Nucleo d'Oro`, `Setta del Monte Hua`, `Cacciatore`).

---

## 4. Italian AI-TL Failure Catalog (`* -> it`)

| # | Failure Mode | Source Trigger | Bad AI Output | Natural Literary `it` |
|---|---|---|---|---|
| 1 | **French Spaces Inside `« »` or `E'` / `qual'è` (`[HARD]`)** | Dialogue / sentence start | `« Qual'è il problema ? » E' impossibile.` | `«Qual è il problema?» È impossibile.` |
| 2 | **Subject Pronoun & Possessive Spam (Anglicism)** | `en`: *"He lowered his eyes and put his hand in his pocket."* | `Lui abbassò i suoi occhi e mise la sua mano nella sua tasca.` | `Abbassò gli occhi e infilò la mano in tasca.` |
| 3 | **`亿 -> miliardo` / `billion -> bilione` (`[HARD]`)** | `zh`: `三亿灵石` / `en`: `three billion` | `tre miliardi` / `tre bilioni` | `trecento milioni di pietre spirituali` (`zh`) / `tre miliardi` (`en`) |
| 4 | **Anglicism False Friends (`attualmente / realizzare / pretendere / sensibile`)** | `en`: *"Actually, he realized she was pretending."* | `Attualmente, realizzò che lei stava pretendendo.` (`attualmente`=currently, `pretendere`=demand!) | `In realtà, si rese conto che stava fingendo.` |
| 5 | **Corporate `Lei` in Ancient Xianxia / Medieval Court** | `zh` disciple to immortal elder | `«Mi scusi, Maestro, Lei ha ragione.»` | `«Perdonatemi, Maestro, Voi avete ragione.»` (`Voi`!) |

- **Counter-Example (`[EXCEPTION]`):** Inside **modern Italian urban/detective fiction**, formal **`Lei`** IS mandatory between adult strangers or police and suspects — do NOT use archaic `Voi` in modern city offices!
- **Ambiguous Case:** `stare + gerundio` (`stava guardando`) vs simple `imperfetto` (`guardava`) — English uses progressive *"was watching"* far more often than natural Italian; prefer clean `imperfetto` (`guardava`, `camminava`) unless emphasizing a moment right in progress!

---

## 5. Source-Specific Pitfalls (`Source × it × Genre`)

- **From `zh`:** Guard `1亿 -> cento milioni` (NEVER `miliardo`); use `passato remoto` + `Voi` in ancient/xianxia narration; verify `Cast Gender Block` for gendered nouns/participles; render `祂` with elevated `Egli` / `Sua Divinità`.
- **From `ja`:** Convey `役割語` and `敬語` via `tu / Lei / Voi` and idiomatic Italian particles/cadence (`dai`, `ma che`, `ebbene`, `su`); preserve dual-meaning ruby twists; decode *wasei-eigo* (`マンション` = condominio / appartamento, NOT villa!).
- **From `ko`:** Separate `'...'` thoughts (*italics*) from `«...»` spoken dialogue; guard `1억 -> cento milioni`; map `반말/존댓말/하오체` cleanly onto `tu / Lei / Voi`.
- **From `en`:** Strip redundant `lui/lei/io` subjects and `suo/sua` possessives on body parts (`la sua mano -> la mano`); replace false friends (`actually -> in realtà`, `realize -> rendersi conto`, `pretend -> fingere`, `parents -> genitori`, `eventually -> alla fine`, `billion -> miliardo`); tame `stare + gerundio` overuse into crisp `imperfetto`.

---

## 6. Target Verification Checklist (`W4`)

- [ ] `«...»` without interior spaces (no French NBSP!), `0` `E'`/`qual'è`/`un'amico` errors, grave/acute accents (`è`/`é`/`È`) accurate.
- [ ] Narrative past (`passato remoto` vs `passato prossimo`) consistent in narration while dialogue stays natural.
- [ ] `tu / Lei / Voi` directed pairs match genre & hierarchy; `0` `亿/억 -> miliardo` or `billion -> bilione` errors.
- [ ] Redundant `lui/lei/suo` and English false friends cleaned; grammatical gender matches `Cast Gender Block`.
