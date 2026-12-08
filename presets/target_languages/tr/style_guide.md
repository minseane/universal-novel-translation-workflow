# Target Language Style Guide — Turkish (`tr`)

> **Authorities:** Türk Dil Kurumu (*TDK Yazım Kılavuzu* — *Kesme İşareti*, *Büyük Harfler*, *Bağlaç olan de/da/ki*), Boğaziçi University EAMT 2023 (*English–Turkish Literary MT*), Göksel & Kerslake (*Turkish: A Comprehensive Grammar*), and Unicode CLDR `tr`.
> **Rule Tiers:** `[HARD]` Mandatory invariant · `[DEFAULT]` High-confidence baseline · `[STYLE_OPTION]` Lock once at `/new` · `[EXCEPTION]` Artistic-intent override.

---

## 1. TDK Orthography: Dotted `İ/i` vs Dotless `I/ı`, Apostrophe & `de/da/ki` (`[HARD]`)

Turkish has four unique mechanical traps that break naive string matching and standard LLM outputs:
1. **`[HARD]` Four Distinct Letters `İ/i` vs `I/ı`:**
   - Dotted uppercase **`İ`** lowercases to **`i`** (`İstanbul -> istanbul`, `İçindekiler -> içindekiler`).
   - Dotless uppercase **`I`** lowercases to **`ı`** (`Işık -> ışık`, `Irmak -> ırmak`).
   - NEVER use ASCII `.lower()`/`.upper()` carelessly (`"I".lower()` produces `"i"` instead of `"ı"`, corrupting words like `Işık` -> `işık`!).
2. **`[HARD]` Proper-Noun Apostrophe (`Kesme İşareti '` — TDK Rules):**
   - Inflectional suffixes attached to **proper names** MUST be separated by an apostrophe (`Lin'in`, `Lin'e`, `Shen'i`, `İstanbul'da`, `Hua Dağı'ndan`), following **Turkish vowel harmony** based on the **spoken pronunciation** of the final syllable (NOT English spelling: `Claude'a` pronounced *Klod-a*, `Alice'in` pronounced *Elis-in*, `Zhou'ya`!).
   - **`[HARD]` TDK Exception:** NEVER place an apostrophe before **derivational suffixes** (`-lı/-li`, `-cı/-ci`, `-lık/-lik`, `-lar/-ler`) or before **institutional/organization names** (`Altın Çekirdek Tarikatı` -> `Altın Çekirdek Tarikatına`, `Avrupa Birliği`, `Türkçe -> Türkçenin`)!
3. **`[HARD]` Clitic Conjunction `de/da` vs Locative Suffix `-de/-da` & `ki` vs `-ki`:**
   - Meaning "also/too" (`de / da`, NEVER `te/ta`!): **SEPARATE word** (`O da geldi.`, `Ben de bilmiyorum.`).
   - Locative "in/at/on" (`-de/-da/-te/-ta`): **ATTACHED suffix** (`Evde kaldı.`, `Savaşta öldü.`).
   - Interrogative particle **`mi / mı / mu / mü`**: ALWAYS **SEPARATE word** (`Geldin mi?`, `Doğru mu?`), even though it harmonizes with the preceding vowel!
4. **Dialogue Typography:** `"..."` (`“...”`) OR Turkish *uzun çizgi* (`— `) at line start (lock ONE at `/new`); internal thoughts in *italics* or `'...'`.

---

## 2. Pronouns (`sen / siz`), Gender-Neutral `o` & Evidential Past (`-di` vs `-miş` — `[HARD]`)

- **Directed `sen` / `siz` Matrix (`A -> B` ≠ `B -> A`):** Lock `sen` (intimate, peers, juniors, enemies) vs `siz` (elders, masters, strangers, nobles) + respectful Turkish kinship/martial vocatives (`Ağabey / Abi`, `Abla`, `Usta`, `Kıdemli Kardeş`, `Üstat`, `Efendim`, `Majesteleri`).
- **Gender-Neutral Third-Person `o` (`[EXCEPTION]` Superpower!):** Like Indonesian and Chinese spoken `tā`, Turkish **`o`** (*he/she/it*) is completely gender-neutral! Preserve deliberate gender ambiguity naturally rather than inventing `adam` or `kadın` early!
- **`[HARD]` Witnessed Past (`-di / -dı / -du / -dü`) vs Reported/Inferential Past (`-miş / -mış / -muş / -müş`):**
  - Turkish **grammatically obligates** choosing between **direct witnessed narrative past (`-di`)** and **hearsay / legend / inference / realization (`-miş`)**!
  - Standard novel narration uses **`-di`** (`Kapıyı açtı ve içeri baktı.`).
  - Rumors, ancient myths, dreams, prophecies, and sudden realizations (*"Turns out he had already left!"*) use **`-miş`** (`Meğer çoktan gitmiş!`, `Efsaneye göre bu kılıç gökten düşmüş.`).
  - Mixing `-di` and `-miş` randomly inside plain narration destroys Turkish narrative reliability — whereas using `-miş` purposefully for myths, unreliable witnesses, and hearsay elevates literary fidelity massively!

---

## 3. Agglutinative Inflection, Word Order & Numbers (`[HARD]`)

- **SOV Syntax & Agglutination (`inflected: true`):** Turkish is verb-final (SOV) and agglutinative; glossary terms take stacked case/possessive suffixes (`Altın Çekirdek -> Altın Çekirdek'i / Altın Çekirdeğini` with consonant softening `k -> ğ`, `p -> b`, `ç -> c`, `t -> d`!). Radar glossary checks are advisory (`target_inflected: true`) — verify root consistency in `W4`!
- **`[HARD]` Numbers & Plurals:**
  - **NEVER attach plural `-lar/-ler` after numerals (`[HARD]`):** `üç kılıç` (NOT `üç kılıçlar`!), `beş öğrenci` (NOT `beş öğrenciler`!).
  - `一万 / 1万 / 1만` = **`on bin` (`10.000`)** (dot `.` thousands, comma `,` decimals).
  - **`一亿 / 1億 / 1억` = `yüz milyon` (`100 milyon`)** — NEVER `bir milyar` (`10^9`, `10×` error!)!
  - `十亿` / `1 billion` (`en`) = **`bir milyar`**.

---

## 4. Turkish AI-TL Failure Catalog (`* -> tr`)

| # | Failure Mode | Source Trigger | Bad AI Output | Natural TDK `tr` |
|---|---|---|---|---|
| 1 | **Plural `-lar/-ler` After Number (`[HARD]`)** | `en`: *"Three disciples drew their swords."* | `Üç öğrenciler kılıçlarını çekti.` | `Üç öğrenci kılıçlarını çekti.` |
| 2 | **Wrong `de/da` Spacing & Missing Apostrophe** | Any sentence | `Oda kılıcı Linin elinde gördü.` (`Oda`=room!) | `O da kılıcı Lin'in elinde gördü.` |
| 3 | **`亿 -> milyar` `10×` Error (`[HARD]`)** | `zh`: `三亿灵石` | `üç milyar ruh taşı` | `üç yüz milyon ruh taşı` |
| 4 | **Excessive Subject Pronouns (`Ben / O`)** | `en`: *"He smiled. He raised his sword."* | `O gülümsedi. O kılıcını kaldırdı.` | `Gülümsedi. Kılıcını kaldırdı.` (Turkish verbs mark person!) |
| 5 | **Wrong `-di / -miş` Evidentiality** | Legend/rumor (`据传` / *"reportedly"*) | `Efsaneye göre ejderha dağı parçaladı.` (Stated as eyewitness fact!) | `Efsaneye göre ejderha dağı parçalamış.` (Authentic hearsay `-miş`!) |

- **Counter-Example (`[EXCEPTION]`):** Fixed folk titles like `Üç Silahşorlar` (The Three Musketeers) or `Kırk Haramiler` (Forty Thieves) keep `-lar/-ler` by idiom — do NOT strip established literary titles!
- **Ambiguous Case:** English/Chinese passive (`"was killed"`) -> Turkish distinguishes `öldürüldü` (passive) vs `öldü` (intransitive) vs `öldürülmüş` (discovered after the fact in a detective scene!) — use `-miş` intentionally when a detective inspects a corpse after the fact!

---

## 5. Source-Specific Pitfalls (`Source × tr × Genre`)

- **From `zh`:** Guard `1亿 -> yüz milyon` (NEVER `milyar`), `1万 -> on bin`; attach vowel-harmonized apostrophe suffixes to Pinyin names (`Lin Qing'in`, `Xiao'ya`); drop redundant `o` pronouns; use `-miş` for legends/rumors (`据传 / 听说`) and `-di` for live action; render `祂` with elevated `O` / `Yüce Varlık`.
- **From `ja`:** Turkish and Japanese share **SOV agglutinative structure** — exploit this natural flow cleanly while preserving `役割語`/`敬語` via `sen/siz` + Turkish vocatives (`Ağabey`, `Üstat`, `Kıdemli`) and dual-meaning ruby!
- **From `ko`:** Like `ja`, Korean shares SOV agglutination with Turkish! Separate `'...'` thoughts from `"..."` speech; guard `1억 -> yüz milyon`; watch vowel harmony on Korean names (`Kim Seo-jin'in`, `Jin-woo'ya`).
- **From `en`:** Invert SVO into natural SOV prose; drop redundant `ben/sen/o` subjects and `-lar/-ler` after numbers; render `1 billion -> bir milyar`; avoid stiff `tarafından` (*by*) passive calques (`onun tarafından açıldı` -> active `onun açtığı` / `o açtı`).

---

## 6. Target Verification Checklist (`W4`)

- [ ] `İ/i` vs `I/ı` case integrity `100%`; TDK apostrophe (`'`) + spoken vowel harmony accurate on proper names (and omitted on institutions/derivational suffixes).
- [ ] `de/da` conjunction vs `-de/-da` suffix and separate `mi/mı/mu/mü` verified `0` errors; `0` `-lar/-ler` after numerals.
- [ ] `0` `亿/억 -> milyar` errors; `-di` (witnessed narration) vs `-miş` (myth/rumor/discovery) consistent.
- [ ] Directed `sen / siz` pairs consistent; redundant `ben/sen/o` and `tarafından` passives cleaned.
