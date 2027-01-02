# Genre Seed — Urban, Modern, Romance & Slice of Life (`urban_modern_romance_sliceoflife`)

> **Scope:** Language-neutral genre seed for contemporary urban fiction, romance (modern, campus, office, entertainment/showbiz, slow-burn, angst, enemies-to-lovers), cozy slice-of-life, and relationship-focused danmei / BL / GL / Romance Fantasy (*RoFan* when paired with `fantasy_xianxia_xuanhuan`). Read once at `NEW` (`Zero Live-Link`).
> **Rule Tiers:** `[HARD]` Mandatory invariant · `[DEFAULT]` High-confidence baseline · `[STYLE_OPTION]` Lock once at `NEW` · `[EXCEPTION]` Artistic-intent override.

---

## 1. Natural Contemporary Voice & Emotional Restraint (`[DEFAULT]`)

Contemporary fiction lives or dies by **audible, believable human speech and subtext**:
- **`[DEFAULT]` Zero Archaic / Translationese Stiffness:** Eliminate archaic diction, bloated formal connectives, and stiff robotic phrasing from casual modern dialogue (no ancient court pronouns in coffee-shop scenes, no bureaucratic passives in intimate arguments).
- **`[HARD]` Preserve Subtext & Unspoken Restraint:** Keep hesitation, unfinished sentences (`...`), polite facades hiding resentment, white lies, and wry understatement intact. **NEVER insert explanatory emotional commentary that the author deliberately left implicit!**
- **`[DEFAULT]` Clean Channel Formatting for Digital Life:** Keep text messages, voice notes, emails, social-media trending posts, and live comment streams visually separated from narration with authentic contemporary cadence.

---

## 2. Directed Relationship Matrix, Intimacy Milestones & Anti-Stereotype Rule (`[HARD]`)

In romance and character-driven contemporary fiction, **the exact moment two characters change how they address each other IS a major plot event**:
- **`[HARD]` Lock Directed Pairs & Exact Shift Triggers (`A -> B` ≠ `B -> A`):**
  - Track formal-to-intimate milestones explicitly across chapters:
    - `zh`: `您 -> 你`, surname+title (`林总 / 沈先生`) -> given name or nickname.
    - `ja`: `苗字+さん -> 下の名前` (`呼び捨て`), `敬語 -> タメ口`.
    - `ko`: `존댓말 -> 반말` (`말을 놓다`), `-씨` -> `오빠 / 형 / 누나 / 언니` or bare name.
    - `fr/es/pt/de/it/ru/tr/hi/vi/th/id`: `vous -> tu`, `usted -> tú`, `Sie -> du`, `Lei -> tu`, `вы -> ты`, `siz -> sen`, `आप -> तुम`, `tôi–anh -> em–anh`, `คุณ -> เธอ/พี่`, `Anda -> kamu`.
  - **NEVER escalate intimacy prematurely** before the canonical turning point, and **NEVER smooth over a cold reversion** (`em–anh` snapping back to `tôi–anh` or `tu` snapping back to `vous` during a betrayal or breakup)!
- **`[HARD]` Anti-Stereotype Gender & Role Discipline (Danmei / BL / GL / Ambiguity):**
  - **NEVER infer character gender, age, or relationship dynamic from genre tags alone!** (Empirical Danmei-EPV & AI-TL studies prove LLMs falsely stereotype assertive characters as male and gentle ones as female when source pronouns are neutral/ambiguous.)
  - Verify `Cast Gender Block` strictly; where the author withholds gender or relationship status deliberately, preserve ambiguity!

---

## 3. Cultural Touchstones, Workplace & Entertainment Registers

- **`[DEFAULT]` Keep the Story's Real-World Setting Authentic:** Do NOT replace Tokyo, Seoul, Beijing, Paris, or New York landmarks, currencies, or school calendars with target-country locations! Localize **conversational idioms and emotional tone**, not geography or currency.
- **Domain Precision (`W2`):** Lock recurring workplace titles (`CEO`, `Director`, `Producer`, `Agent`, `Trainee`, `Class Representative`, `Senior/Junior` school years), entertainment-industry terms (`trending search`, `PR crisis`, `fandom`, `billing order`), and medical/legal touches cleanly in `MASTER_GLOSSARY.json`.
- **Honorific & Kinship Nuances (`Source × Target × Genre`):** Remember `老师` (`zh` showbiz), `先生` (`ja` artists/doctors), `哥/姐` (`zh`), `오빠/형/언니/누나` (`ko`), and `พี่/น้อง` (`th`) frequently denote workplace/social warmth rather than biological family or schoolteachers!

---

## 4. Recurring Genre Failure Families & Counter-Examples

1. **Premature Pronoun Intimacy / Flattened Cooling-Off:** Turning icy workplace dialogue (`"Mr. Shen, the contract is ready."`) into overly warm personal phrasing (`"Anh Thẩm ơi..."` / `"Tu as reçu le contrat ?"`) twenty chapters too early.
2. **Treating Playful/Fandom Pet Names as Literal Marriage:** Characters jokingly calling someone *"hubby/wife"* (`老公/老婆`) or fandom teasing — translate pragmatic teasing tone rather than literal marital status unless canon confirms marriage!
3. **Slang Chronology Drift (MQM *Temporal Effect*):** Injecting fleeting 2026 internet memes into a story set in 1998 or 2005 destroys period authenticity — match slang era to the story's setting!
4. **Counter-Example (`[EXCEPTION]`):** When characters in a modern entertainment/campus novel **rehearse a historical period drama script, read classical poetry, or attend a formal wedding/funeral**, switch cleanly to the elevated/archaic register **inside that embedded performance** and return to modern cadence once the scene cuts!
5. **Ambiguous Case:** Polite hedging/refusal (`ja` `大丈夫`, `zh` `随便 / 不好意思`, `ko` `괜찮아요`) in romantic misunderstandings — preserve the delicate ambiguity that drives the misunderstanding rather than spelling out *"She secretly meant yes!"*.

---

## 5. Verification Checklist (`W2` / `W4`)

- [ ] Every directed character pair (`A -> B` ≠ `B -> A`) honors current intimacy tier and exact shift triggers (`0` premature intimacy, `0` erased cold reversions).
- [ ] `0` genre-tag gender/role stereotypes; `Cast Gender Block` matches gendered target languages (`es/pt/fr/de/it/ru/ar/hi`) 100%.
- [ ] Slang era matches story timeline (`0` *Temporal Effect* anachronisms); setting geography/currency preserved authentically.
- [ ] Subtext, pauses (`...`), digital chat channels, and embedded drama/poem quotes (`[EXCEPTION]`) kept distinct and un-overexplained.
- [ ] Preserve comic force, swearing, intimacy and deliberate restraint as the relationship shifts.
