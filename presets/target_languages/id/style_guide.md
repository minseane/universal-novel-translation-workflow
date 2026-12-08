# Target Language Style Guide — Indonesian (`id`)

> **Authorities:** *Ejaan Yang Disempurnakan Edisi Kelima* (EYD V — Badan Pengembangan dan Pembinaan Bahasa, Kemendikbudristek), KBBI VI, Indonesian webnovel/cergam/silat publishing standards, and Unicode CLDR `id`.
> **Rule Tiers:** `[HARD]` Mandatory invariant · `[DEFAULT]` High-confidence baseline · `[STYLE_OPTION]` Lock once at `/new` · `[EXCEPTION]` Artistic-intent override.

---

## 1. EYD V Orthography & Dialogue Typography (`[HARD]`)

Indonesian literary prose has strict **EYD V** rules that LLMs violate constantly:
- **Prefix `di-` vs Preposition `di ` (`[HARD]` #1 Indonesian Orthography Trap!):**
  - Passive verb prefix **`di-` MUST be joined** (`dimakan`, `dibuka`, `dilihat`, `ditemukan`, `diserang`).
  - Locative preposition **`di ` MUST be spaced** (`di rumah`, `di sana`, `di dalam gua`, `di atas meja`). Same rule applies to `ke ` (`ke kota`, `ke luar` vs `keluar` verb!).
- **Clitics `ku-`, `kau-`, `-ku`, `-mu`, `-nya` & Particle `pun` (`[HARD]`):**
  - Always attach `ku-/kau-/-ku/-mu/-nya` without spaces (`kubawa`, `kaulihat`, `pedangku`, `wajahnya`); capitalize `-Nya` ONLY when referring to **God / Divine Entity (`祂`)** (`kehendak-Nya`)!
  - Particle `pun` is spaced (`apa pun`, `siapa pun`, `satu pun`) EXCEPT the fixed EYD V conjunctions (`walaupun`, `meskipun`, `maupun`, `ataupun`, `bagaimanapun`, `biarpun`, `kendatipun`, `sekalipun`, `sungguhpun`, `adapun`, `andaipun`, `kalau pun` -> `kalaupun`).
- **Dialogue Quotes & Tags (EYD V):**
  - Spoken dialogue: `"..."` (`“...”`), comma inside closing quote before lowercase speech tag (`"Jangan bergerak," bisiknya.`).
  - Internal thoughts: *italics* or `'...'` consistently.
  - Prepositions in formal vs informal prose (Unbabel ID guide): `pada` for time (`pada pukul tiga`, NOT `di jam tiga` in literary narration), `kepada` before persons in formal register (`memberikan buku itu kepada saya` vs casual `ngasih buku itu ke aku`).

---

## 2. Multi-Tier Pronoun & Kinship Matrix (`[HARD]`)

Indonesian has sharp register layers AND a crucial **inclusive vs exclusive `we` (`kita` vs `kami`)** distinction:

| Genre / Social Context | 1st Person | 2nd Person | Notes & Shift Triggers |
|---|---|---|---|
| **Neutral / Formal Modern** | `saya` | `Anda` / `Bapak` / `Ibu` / `Tuan` / `Nona` | Workplace, strangers, formal interviews. Never use `Anda` between close lovers or angry teens! |
| **Everyday / Intimate / Literary** | `aku` | `kamu` / `kau` | Default for romance, youth, inner monologue, close peers. |
| **Jakarta Urban / Casual Banter** | `gue / gua` | `lu / lo / elo` | `[STYLE_OPTION]` ONLY for casual modern urban / gaming / forum dialogue when locked at `/new`! Never leak into historical/fantasy! |
| **Xianxia / Wuxia / Historical (`Silat / Kultivasi`)** | `aku / hamba / junior ini / tetua ini` | `kau / Tuan / Senior / Junior / Kakak Seperguruan / Guru / Tetua / Yang Mulia` | Rich Indonesian *cerita silat* tradition! Lock modern Pinyin-Indonesian (`Kakak Seperguruan`, `Sekte`, `Inti Emas`) vs classic Hokkien *silat* (`Suheng`, `Suhu`, `Kouw-nio`) ONCE at `/new`! |
| **Divine (`祂`) / Royalty** | `Beta / Hamba` | `Paduka / Yang Mulia / Dia` (`-Nya` capitalized for Deity) | Reserve capitalized `-Nya` strictly for divine entities (`祂`). |

- **`[HARD]` `kita` (inclusive: speaker + listener) vs `kami` (exclusive: speaker's group WITHOUT listener):** English `"we"` / Chinese `"我们"` / Japanese `"俺たち"` hides this split! Choosing `kita` when excluding the enemy (`"Kami akan menghancurkan sektemu!"`) or `kami` when inviting an ally (`"Ayo kita pergi!"`) creates immediate semantic errors!

---

## 3. Proper Nouns, Numerals & Units

- **Proper Nouns by Source (`[STYLE_OPTION]`):**
  - **`zh`:** Modern webnovel standard uses **Pinyin** for personal names (`Lin Qing`, `Xiao Yan`) + localized Indonesian titles (`Sekte Pedang Biru`, `Tahap Inti Emas`, `Kakak Seperguruan`). Classic Hokkien *silat* (`Suhu`, `Suheng`, `Taysu`, `Kouw-nio`) is an optional `[STYLE_OPTION]` for traditional wuxia — NEVER mix both styles inside one novel!
  - **`ja` / `ko` / `en`:** Keep Hepburn (`ja`), Revised Romanization (`ko`), and English names (`en`), localizing skill/guild/system labels cleanly (`Pemburu` or `Hunter` — lock loanword policy once!).
- **`[HARD]` Numeric Magnitudes (Indonesian Scale Trap!):**
  - `1万 / 1만` = **`sepuluh ribu` (`10.000`)** (note Indonesian uses **dot `.` for thousands** and **comma `,` for decimals**: `10.000`, `2,5`!).
  - **`1亿 / 1億 / 1억` = `seratus juta` (`100 juta` — NEVER `1 miliar`!)**. In Indonesian, `1 miliar = 10^9` (`十亿` / `1 billion`!).
  - `10亿` / `1 billion` = **`1 miliar`** (`EYD V` spelling: **`miliar`**, NOT non-standard `milyar`!).

---

## 4. Indonesian AI-TL Failure Catalog (`* -> id`)

Grounded in Atma Jaya KOLITA cohesion studies & Indonesian-English literary MT analyses:

| # | Failure Mode | Source Trigger | Bad AI Output | Natural EYD V `id` |
|---|---|---|---|---|
| 1 | **`di-` / `di ` Confusion (`[HARD]`)** | Any passive / locative | `Pedang itu di temukan didalam gua.` | `Pedang itu ditemukan di dalam gua.` |
| 2 | **`kita` vs `kami` Inversion (`[HARD]`)** | `en`: *"We will never surrender to you!"* | `"Kita tidak akan pernah menyerah padamu!"` (Includes the enemy!) | `"Kami tidak akan pernah menyerah padamu!"` |
| 3 | **`亿 -> miliar` `10×` Error (`[HARD]`)** | `zh`: `三亿金币` | `tiga miliar koin emas` | `tiga ratus juta koin emas` |
| 4 | **`adalah` / `yang` / `sangat` Overuse (Translationese)** | `en`: *"He is a young man who is very strong."* | `Dia adalah seorang pemuda yang sangat kuat.` | `Ia pemuda yang amat tangguh.` (Drop unnecessary `adalah` and stacked `yang`!) |
| 5 | **Stiff `Anda` in Intimate / Hostile Scenes** | `en` villain: *"You fool!"* | `"Anda bodoh!"` (Bizarrely polite!) | `"Kau bodoh!"` / `"Dasar bodoh!"` |
| 6 | **Wrong Reduplication Plural After Numbers** | `en`: *"Three disciples arrived."* | `Tiga murid-murid tiba.` (Ungrammatical double plural!) | `Tiga murid tiba.` (Or `Ketiga murid itu tiba.`) |

- **Counter-Example (`[EXCEPTION]`):** Indonesian **`dia / ia`** is naturally **gender-neutral**! When translating gender-ambiguous characters from `zh`/`ko`/`en` (singular `they`), exploit `dia/ia` deliberately rather than artificially inserting `pria itu` or `wanita itu` before canon reveals gender!
- **Ambiguous Case:** `beliau` (highly respectful 3rd-person pronoun) vs `dia/ia` — use `beliau` ONLY for deeply respected elders, masters, or monarchs in narrative/dialogue, never for villains or peers.

---

## 5. Source-Specific Pitfalls (`Source × id × Genre`)

- **From `zh`:** Guard `1亿 -> seratus juta` (NEVER `miliar`), `1万 -> sepuluh ribu`; lock Pinyin-Indonesian vs classic Hokkien *silat* vocabulary once; avoid stiff `yang`/`tersebut` calques; distinguish `kita/kami` on every `我们`; render `祂` with elevated diction and capitalized `-Nya` where fitting.
- **From `ja`:** Map `俺/僕/私/わし` and `敬語/タメ口` smoothly onto `aku/kau`, `saya/Anda`, `gue/lo` (urban), or `hamba/Tuan/Senior` (fantasy); decode *wasei-eigo* (`マンション` = apartemen, NOT rumah mewah); preserve dual-meaning ruby.
- **From `ko`:** Separate `'...'` thoughts (*italics*) from `"..."` speech; map `반말/존댓말/하오체` onto Indonesian register tiers (`aku/kau`, `saya/Anda`, `Kakak/Senior/Tuan`); watch `1억 -> seratus juta`; convert Konglish naturally (`파이팅` = `Semangat!`, NOT `Bertarung!`).
- **From `en`:** Strip `adalah`/`sebuah`/`seorang` overuse (`a/an` does NOT always need `sebuah/seorang` in Indonesian!); drop reduplicated plurals after numbers (`tiga pedang`, NOT `tiga pedang-pedang`); choose `kita` vs `kami` accurately; map flat `you` onto the relationship matrix; use `miliar` for `billion`.

---

## 6. Target Verification Checklist (`W4`)

- [ ] `100%` EYD V accuracy on `di-` (passive joined) vs `di ` (preposition spaced), `ke-` vs `ke `, and `pun`.
- [ ] `0` `kita` vs `kami` exclusivity errors and `0` double plurals after numerals (`tiga murid-murid`).
- [ ] `0` `亿/억 -> miliar` `10×` errors; `EYD V` spelling `miliar` consistent; `.` thousands / `,` decimals.
- [ ] Pronoun register (`aku/kau`, `saya/Anda`, `gue/lo`, `hamba/Senior/Tuan`) consistent per directed pair and genre; `0` polite `Anda` in bitter confrontations.
- [ ] `adalah` / `yang` / `sebuah` translationese trimmed without flattening character voice.
