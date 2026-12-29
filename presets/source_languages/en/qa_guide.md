# Source Language QA Guide — English (`en`)

> **Scope:** English-original webnovels, Progression Fantasy, LitRPG, Sci-Fi, Literary Fiction, and translated-to-English relay texts from RoyalRoad, ScribbleHub, Wattpad, SpaceBattles, Archive of Our Own (AO3), Kindle/EPUB, and direct author manuscripts.
> **Rule Tiers:** `[HARD]` Mandatory invariant · `[DEFAULT]` High-confidence baseline · `[STYLE_OPTION]` Lock once at `NEW` · `[EXCEPTION]` Artistic-intent override.

---

## 1. Raw Platform Ecosystem & Real-World Structural Traps

1. **Platform Fingerprints (`[HARD]` inspect during `NEW` R1 probe):**
   - **RoyalRoad (RR) & ScribbleHub:**
     - Heavy use of **styled HTML `<table>` / `<div>` LitRPG blue-box stat sheets**! When converted naively to plain `.txt`, tables collapse into garbled single columns or lost stat labels (`HP` separated from `450/500`). Verify table extraction cleanly at `W1` (`convert-source`) into consistent Markdown tables or structured `[ ... ]` blocks.
     - **Author Notes (`A/N`, top-of-chapter / bottom-of-chapter boxes)** often contain Patreon advance-chapter promos, Discord invites, polls, or errata.
     - **Anti-Scraper Watermark Injection (`[HARD]`):** RoyalRoad dynamically injects invisible/CSS-hidden anti-theft lines into scraped chapters (`"This story has been stolen from Royal Road..."` or `"If you spot this narrative on Amazon..."`). Always inspect `probe-source` samples and strip confirmed scraper-injection banners cleanly!
     - **Decimal & Named Interludes:** `Chapter 42`, `Interlude 42.5`, `Chapter IV`, `Prologue`, `Epilogue`, `Side Story` — keep exact chapter mapping in `CHAPTER_MAP.csv` without renumbering interludes out of order!
   - **Kindle / Commercial EPUBs & Wattpad:**
     - Non-body front/back matter (`Copyright`, `Dedication`, `Also by the Author`, `Table of Contents`, `Acknowledgments`, `About the Author`) must be separated cleanly from story chapters during `W1`.
     - Scene dividers (`<hr/>`, `* * *`, `~ ~ ~`, ornamental glyphs) mark crucial POV/time jumps; never collapse them into ordinary paragraph breaks.
   - **Relay-Translation Warning (`[HARD]`):** If an English source is itself a fan-translation of a `zh`/`ja`/`ko` original, flag it at `NEW` — avoid propagating relay distortions (e.g., an English relay mistranslating `一亿` as "1 billion") into a third language!

---

## 2. Encoding, CP1252 Mojibake & False-Heading Guards

- **`[HARD]` Encoding Fallback Priority:** `utf-8-sig` -> `utf-8` -> `cp1252` (Windows Western European smart quotes `“”‘’`, em-dash `—`, ellipsis `…`) -> `latin-1`.
- **Classic UTF-8 / CP1252 Double-Encoded Mojibake:** Watch for `â€™` (`’`), `â€œ` (`“`), `â€\x9d` (`”`), `â€”` (`—`), `â€¦` (`…`), `Ã©` (`é`). If detected during `probe-source`, repair cleanly at `W1` before chunking — mojibake silently breaks quote pairing, dialogue detection, and target punctuation gates!
- **Classic `false_heading_guards`:**
  - Ordinary sentences beginning with `Part of him...`, `Act like nothing happened...`, `Chapter one of his life was over.` (Ensure heading regex requires numeric/Roman/explicit chapter label, NOT bare `Part` or `Act` followed by prose!).
  - Quoted chapter titles inside dialogue (`"Chapter 12 is where the trap springs," she said.`).
  - LitRPG box labels (`Status`, `Level Up!`, `System Notification`) must remain inline blocks, not chapter splits.

---

## 3. Pronouns (`I / you` Flatness, Singular `they`) & Tense Discipline

1. **Expanding Flat `I / you` Into Pronoun-Rich Targets (`[HARD]` — Highest-Impact `en -> *` Trap!):**
   - English uses ONE universal `I` and ONE universal `you` across emperors, lovers, bitter enemies, siblings, strangers, and gods!
   - When translating into **`vi`, `ja`, `ko`, `th`, `id`, `ru`, `fr`, `de`, `es`, `pt`, `it`, `ar`, `tr`, `hi`**, LLMs routinely default to a single stiff pronoun pair (`tôi – bạn`, `あなた`, `당신`, `вы`, `vous`, `usted`) for EVERY character!
   - `[HARD]` Build the **Pair-Wise Pronoun & Formality Matrix (`A -> B` ≠ `B -> A`)** in `CAST_RELATIONS.json` using age, rank, emotional closeness, and context cues (contractions, surname vs first name, `sir/ma'am`, slang vs formal diction in English!).
   - **Translating `you` into `ja` / `ko` / `vi`:** Remember English uses `you` constantly (`"Do you want coffee?"`), whereas `ja` (`あなた` sounds cold/wifely!) and `ko` (`당신` can sound confrontational!) prefer **name + title or zero-pronoun**, and `vi` requires exact kinship/relationship pronouns (`anh / em / cậu / mày / ngài`).
2. **Singular `they` (Gender-Neutral / Non-Binary / Unrevealed Identity — `[HARD]`):**
   - English `they/them` serves THREE distinct functions: (a) plural group, (b) generic/unknown single person (*"Someone left their cloak"*), (c) deliberately non-binary character or masked mystery figure!
   - Never carelessly collapse singular `they` into plural *họ / 彼ら / они* when referring to ONE person, and never invent a binary gender for an intentionally unrevealed culprit or non-binary character!
3. **Narrative Tense & Free Indirect Discourse:**
   - English distinguishes **Past Simple** (standard narration), **Past Perfect** (`had done` — flashbacks), **Present Simple** (YA / thriller immediate narration), and **Free Indirect Discourse** (character's unspoken thoughts blended seamlessly into 3rd-person past tense without quotes: *"He stared at the locked door. Great. Just his luck."*).
   - `[HARD]` Preserve the boundary between narrator facts and character free indirect thoughts — do NOT flatten sarcastic internal beats into neutral narrator statements!
   - Trace the focus of only. Read would for habit, condition or future in the past. With needn't have done the action happened. With didn't need to check the scene before inferring that. For unresolved W2B usage consult Cambridge or Merriam-Webster and the original publisher for IP spellings.

---

## 4. Register, Voice, Regional Variants & Subtext

- **Regional Source Variants (`en-US`, `en-GB`, `en-AU`, Regional Dialects):**
  - Watch lexical false traps between US and UK English: `first floor` (ground floor in US vs 2nd floor in UK!), `chips` (fries vs crisps), `pants` (trousers vs underwear!), `torch` (flashlight in UK vs flaming torch in fantasy!), `rubber` (eraser in UK vs condom in US!), `boot` (car trunk vs footwear), `pissed` (angry in US vs drunk in UK!).
- **Dialogue Register Markers Hidden in English Syntax:**
  - Contractions (`cannot` vs `can't` vs `ain't`), Latinate vs Anglo-Saxon diction (*"commence"* vs *"start"*), politeness hedges (*"Would you mind..."* vs *"Move."*), and profanity intensity are the **primary clues** for choosing target formality/pronoun tiers!
- **Understatement & Deadpan Irony:** British and dry literary English frequently understate massive emotions (*"That was rather unfortunate," he said, staring at his severed arm*). Do NOT inflate understated irony into melodrama, and do NOT flatten dry sarcasm into literal sincerity!

---

## 5. Proper Nouns, Fantasy Coinages & LitRPG Terminology

- **Speaking Names / Descriptive Titles (`Shadowblade`, `Ironhold`, `The Unbroken`, `Ashborn`):**
  - `[STYLE_OPTION]` Lock a clear policy at `NEW` for each category in `MASTER_GLOSSARY.json`:
    - **Personal names** (`Arthur`, `Elena`, `Kaelen`): usually keep Latin (`vi`, `en`, `es`, `id`, `pt`, `fr`, `de`, `tr`, `it`) or standard phonetic transcription (`ja` katakana, `ko` Hangul, `zh` standard transliteration, `ru` Cyrillic, `ar`, `th`, `hi`).
    - **Descriptive epithets, guilds, skills, spells, dungeon names** (`[Shadow Step]`, `Order of the Pale Dawn`, `Mana Core`): usually translate meaningfully into target language so LitRPG mechanics stay readable, locking exact strings in `MASTER_GLOSSARY.json`!
- **Acronyms & RPG Abbreviations:** `HP`, `MP`, `STR/AGI/INT/WIS/VIT`, `DPS`, `AoE`, `DoT`, `Cooldown`, `EXP/XP`, `Lv.`, `Boss`, `NPC` — decide per target preset whether to keep international RPG abbreviations or localize (`STR -> Sức mạnh / 力量 / Сила`) consistently across every stat table!

---

## 6. Units, Numbers, Phrasal Verbs & Idioms

- **Imperial vs Metric Units (`[STYLE_OPTION]`):**
  - English fiction uses `miles`, `yards`, `feet`, `inches`, `pounds`, `ounces`, `Fahrenheit`, `gallons`, `stone` (UK weight = 14 lbs!).
  - **NEVER convert numbers silently if precision or era matters** (e.g., medieval fantasy *"six feet tall"*, *"ten leagues"* -> preserve traditional unit or round naturally only if Operator locks metric localization; NEVER turn *"he stood six feet tall"* into an absurd *"he stood 1.8288 meters tall"*!).
  - **English Large Numbers:** `1 billion` = `10^9` (`十亿` in `zh`/`ja`, `10억` in `ko`, `1 tỷ` in `vi`, `mil millones` in `es`, `100 करोड़` in `hi`!). `1 trillion` = `10^12`. (Note: archaic British *billion* = `10^12` is obsolete in modern webnovels, but watch pre-1970s texts!).
- **Phrasal Verbs & Idiomatic Expressions (`[HARD]`):**
  - English phrasal verbs (`give up`, `put off`, `break down`, `turn out`, `pull off`, `take after`, `call out`, `go through with`) CANNOT be translated compositionally (`verb + preposition`).
  - Watch **false-friend idioms & dead metaphors**: *"break a leg"*, *"bite the bullet"*, *"spill the beans"*, *"cold feet"*, *"out of the blue"*, *"on the fence"*, *"read the room"*, *"a chip on his shoulder"*. Translate the idiomatic meaning and tone, never word-for-word!

---

## 7. Onomatopoeia, Italics & Dialogue Formatting

- **Italics Carry 5 Distinct Functions in English Fiction (`[HARD]`):**
  1. **Unspoken internal monologue** (*This can't be happening*, he thought.)
  2. **Vocal stress / contrast** ("I didn't say *he* stole it.")
  3. **Telepathy / System voice / Foreign words** (*Move now!*)
  4. **Titles of works / Ships / Spells**
  5. **Flashbacks / Dream sequences**
  - `[HARD]` Preserve the semantic function of italics when converting plain-text or translating into scripts without true italics (`zh`, `ja`, `ko`, `th`, `ar`, `hi` — use quotes, brackets, emphasis dots, bold/spacing, or phrasing particles instead of dropping the stress!).
- **Em-Dashes (`—`) vs Ellipses (`...`):** In English dialogue, an em-dash at the end of speech (`"Wait, don't—"`) marks a **sharp interruption**, whereas an ellipsis (`"Wait, I thought..."`) marks **trailing off / hesitation**. Keep this distinction sharp in target punctuation!

---

## 8. Source-Specific AI-TL Failure Catalog (`en -> *`)

Grounded in WMT23/WMT24 literary studies, ANLP 2026 (`EN->JA`), and EAMT 2023 (`EN->TR`):

| # | Failure Mode | Concrete `en` Trigger | Typical AI Failure | Correct Shift-Left Handling |
|---|---|---|---|---|
| 1 | **Robotic Universal `you` (`[HARD]`)** | `"You really think you can stop me?"` (villain to hero) | Translates `you` into `あなた` (`ja`), `당신` (`ko`), `bạn` (`vi`), or polite `Sie` (`de`) | Map `I/you` from relationship matrix (`vi`: `ngươi / mày`; `ja`: `てめえ / お前`; `ru`: `ты`; `fr`: `tu`). |
| 2 | **Calqued Passive & Nominalized English Syntax (`翻译腔` / Anglophone Translationese)** | `"There was a sense of dread that could be felt by everyone in the room."` | Produces bloated passive calques (`被…感觉到`, `được cảm thấy bởi mọi người`) | Restructure into active, natural target-language syntax (*"Nỗi kinh hoàng bao trùm cả căn phòng"* / *"部屋中を恐怖が包んだ"*). |
| 3 | **Literal Genre Convention Failure (ANLP 2026)** | Detective climax: `"You are the real murderer!"` into `ja` | Literal `本当の殺人者` instead of genre-idiomatic `真犯人` | Respect target genre register & idiomatic convention over dictionary glosses! |
| 4 | **Flattening Metaphors Into Literal Facts** | `"He was a ghost in his own house."` | Translates as *"He was literally a ghost"* or explains it away awkwardly | Preserve figurative imagery or adapt to an equivalent target metaphor without losing literary force. |
| 5 | **Singular `they` Mistranslation** | `"The hooded stranger raised their blade."` | Translates `their` as plural *"lưỡi kiếm của họ"* (implying a crowd!) or forces masculine *"hắn"* | Keep singular + gender-ambiguous (*"kẻ trùm mũ giơ lưỡi kiếm lên"* / *"フードの人物が刃を掲げた"*). |
| 6 | **UK/US Lexical False Friend** | UK fantasy/modern: `"He grabbed his torch and checked the boot."` | Translates as *"ngọn đuốc"* (flaming torch) and *"chiếc ủng"* (boot) in a modern car scene! | Verify regional source dialect (`en-GB` -> flashlight + car trunk!). |
| 7 | **Dropping Emphasis Stress from Italics** | `"I didn't ask *you*."` | Flat *"Tôi không hỏi anh."* (loses contrastive focus!) | Carry focus via target syntax/particles (*"Người tôi hỏi đâu phải là anh."* / *"君に聞いたわけじゃない。"*). |
| 8 | **Broken LitRPG Stat Table Alignment** | Multi-column HTML `<table>` stats | Scrambles stat names and values across lines | Verify structured stat tables line-by-line in `W1` & `W4` (`0` shifted numbers). |

- **Counter-Example (`[EXCEPTION]`):** When an English author uses **deliberately broken grammar, dialect spelling, or terse noir fragments** (*"Rain. Cold. No gun. Bad night."*), do NOT smooth it into polished full sentences with conjunctions!
- **Ambiguous Case:** English **emphatic `did`** / **tag questions** / **modal `must` (`He must have left` = deduction vs `He must leave` = obligation)** — verify epistemic vs deontic sense before translating so deduction never turns into a command!

---

## 9. 3D Cross-Dimension Notes & W2–W4 Shift-Left Verification Checklist

- **3D Interactions (`en × Target × Genre`):**
  - *`en -> zh / ja / ko / vi / th`:* Break deeply nested English relative clauses (`who/which/that`) into flowing paratactic clauses; avoid stacked `的` (`zh`), `の` (`ja`), `của / mà` (`vi`); map `I/you` onto full target pronoun matrices.
  - *`en -> es / pt / fr / de / it / ru / ar / hi`:* Enforce mandatory grammatical gender agreement on adjectives/past participles (`ru`, `ar`, `hi`, `es`, `fr`, `pt`, `it`) using confirmed cast cues where applicable, plus target dialogue typography (`—` raya/travessão, `«\u00A0...\u00A0»` NBSP, `„...“` German quotes).
  - *Genre pivot:* **LitRPG/Progression Fantasy** prioritizes exact stat-table integrity and crisp skill-name consistency; **Literary/Mystery** prioritizes free indirect discourse, ambiguity, and dry understatement.
- **W2–W4 Shift-Left Checklist:**
  - [ ] `0` CP1252 mojibake (`â€™`), `0` RoyalRoad anti-scraper injection banners, `0` Patreon/Next-Chapter navigation footers.
  - [ ] LitRPG stat tables and numeric values intact `1:1` after text extraction and translation.
  - [ ] Every `I / you` pair mapped onto target relationship/formality matrix (`0` robotic universal `you`); singular `they` verified singular & non-spoiling.
  - [ ] Emphasis italics (`*word*`), em-dash interruptions (`—`) vs trailing ellipses (`...`), and UK/US lexical traps verified.
  - [ ] Passive/relative-clause Anglophone translationese eliminated while preserving deliberate terse/dialect voice.
