# Target Language Style Guide — Thai (`th`)

> **Authorities:** Royal Society of Thailand (*ราชบัณฑิตยสภา*) transliteration & spacing guidelines (`การเว้นวรรค`), ReadAWrite / Dek-D / Thai commercial webnovel & xianxia publishing standards, Thai stylometric LLM studies (JSEL 2025), and Unicode CLDR `th`.
> **Rule Tiers:** `[HARD]` Mandatory invariant · `[DEFAULT]` High-confidence baseline · `[STYLE_OPTION]` Lock once at `NEW` · `[EXCEPTION]` Artistic-intent override.

---

## 1. Script, Clause Spacing (`การเว้นวรรค`) & Punctuation (`[HARD]`)

Thai is an **unspaced-word script (`word_spaced: false`)**, caseless (`case_sensitive: false`), where spaces serve as **phrase/clause delimiters** (roughly analogous to English commas and periods!):
- **`[HARD]` NEVER Strip Natural Clause Spaces & NEVER Add Word-by-Word Spaces:**
  - Thai does NOT put spaces between every word, and does NOT use periods `.` at the end of Thai prose sentences — instead, a **single space separates clauses and sentences**!
  - NEVER run naive whitespace-collapsing or punctuation-stripping scripts that erase Thai clause breaks or tack English periods onto every Thai sentence!
- **Mai Yamok (`ๆ` — Reduplication Mark — `[HARD]` Royal Society Rule):**
  - Place a **space BEFORE and AFTER `ๆ`** (`ค่อย ๆ เดิน`, `ช้า ๆ`), except when followed directly by a closing quote or punctuation (`"จริง ๆ!"`).
- **Dialogue Typography:** Spoken dialogue uses `"..."` (`“...”`); internal thoughts use `'...'` (`‘...’`) or *italics* consistently. Ellipsis `...` and exclamation `!` are standard in webnovels; question marks `?` are common in Thai webnovels (`[STYLE_OPTION]` keep or use natural Thai question particles `หรือ / ไหม / เหรอ`). Avoid mixing Thai digits (`๐-๙`) and Arabic digits (`0-9`) randomly — modern webnovels default to `0-9` (`[STYLE_OPTION]`).

---

## 2. Ultra-Rich Thai Pronoun, Particle & `ราชาศัพท์` Matrix (`[HARD]`)

Thai rivals Vietnamese and Japanese in **social-hierarchy pronoun richness** — flattening Thai pronouns destroys characterization instantly:

| Genre / Social Relationship | 1st Person | 2nd Person | Sentence-Final Particles & Notes |
|---|---|---|---|
| **Xianxia / Wuxia / Historical (`จีนโบราณ / กำลังภายใน`)** | `ข้า` (neutral/proud), `ข้าน้อย / ผู้น้อย` (humble junior), `ศิษย์` (disciple), `เปิ่นจั้ว / ท่านผู้นี้` (sovereign/elder), `หม่อมฉัน` (court woman to royal) | `เจ้า` (peer/junior/hostile), `ท่าน` (respectful), `ศิษย์พี่ / ศิษย์น้อง` (sect), `ผู้อาวุโส` (elder), `แม่นาง / คุณชาย / คุณหนู` | `ขอรับ` (male polite), `เจ้าค่ะ` (female polite), `เถิด / เถอะ`, `เล่า`, `กระมัง` — **NEVER leak modern `ครับ/ค่ะ` into ancient Chinese xianxia!** |
| **Modern Polite / Workplace** | `ผม` (male), `ดิฉัน / ฉัน` (female) | `คุณ` / `พี่` / `น้อง` / title | `ครับ` (male), `ค่ะ / คะ` (female — **`[HARD]` `คะ` for questions/calls, `ค่ะ` for statements/answers!**) |
| **Modern Casual / Peers / Romance** | `ฉัน / เรา` (neutral), `พี่ / น้อง` (affectionate), `เค้า` (cute) | `เธอ / นาย / แก / พี่ / น้อง` | `นะ`, `สิ`, `ล่ะ`, `เหรอ`, `จ้ะ` — track shifts from `คุณ` -> `พี่/น้อง` or `เธอ`! |
| **Rough / Close Friends / Enemies** | `กู` (very rough/intimate) | `มึง` (very rough/hostile) | Reserve strictly for coarse banter, street thugs, or fierce brawls; NEVER leak into polite characters! |
| **Royalty / Deities (`祂` / `ราชาศัพท์`)** | `ข้าพระพุทธเจ้า / หม่อมฉัน / กระหม่อม` | `ฝ่าบาท / พระองค์ / ท่านเทพ` | Use authentic **`ราชาศัพท์`** (royal register: `ตรัส`, `เสด็จ`, `ทรง...`, `พระเนตร`) for kings/gods when appropriate to genre! |

- **`[HARD]` `คะ` vs `ค่ะ` Spelling Rule:** One of the most visible Thai errors — **`คะ`** (high tone) for questions/vocatives (`จริงเหรอคะ?`, `พี่คะ`), **`ค่ะ`** (falling tone) for statements/responses (`ใช่ค่ะ`, `ขอบคุณค่ะ`).

---

## 3. Proper Nouns & Thai Exact Alignment with `万` (`หมื่น`) (`[HARD]`)

- **Proper Nouns by Source (`[STYLE_OPTION]` lock at `NEW`):**
  - **`zh`:** Modern Thai webnovel standard uses **Thai-adapted Pinyin** (`หลินชิง`, `เซียวเหยียน`, `ฉินเฟิง`), whereas classic Thai *กำลังภายใน* (wuxia) uses **Teochew (`แต้จิ๋ว`)** conventions (`เล้งฮู้ชง`, `จอมยุทธ์`, `สำนักหัวซาน`). **Lock ONE policy at `NEW`** — NEVER mix Pinyin and Teochew for the same character or sect!
  - **`ja` / `ko` / `en`:** Follow Royal Society of Thailand phonetic transcription (`ฮารุกะ`, `ชินจูกุ`, `คิมซอจิน`, `อาร์เธอร์`), locking exact Thai spelling of every name in `MASTER_GLOSSARY.json` (Thai vowel length `ะ/า`, `ิ/ี` and tone marks easily drift if unguided!).
- **`[HARD]` Thai Numeric Magnitudes — Natural `หมื่น / แสน` Match + `亿` Trap:**
  - Thai has native exact words for **`10,000` = `หมื่น`** (1:1 match with `万 / 만`!) and **`100,000` = `แสน`**! Use them naturally (`สามหมื่น` = `三万`, `สามแสน` = `三十万`).
  - **`一亿 / 1億 / 1억` = `หนึ่งร้อยล้าน` (`100 ล้าน` — NEVER `หนึ่งพันล้าน`!)**. In Thai, `หนึ่งพันล้าน` = `10^9` (`1 billion` / `十亿`)!

---

## 4. Thai AI-TL Failure Catalog (`* -> th`)

Grounded in JSEL 2025 (*English Linguistic Traces in Thai Human vs LLM Translation*):

| # | Failure Mode | Source Trigger | Bad AI Output | Natural Literary `th` |
|---|---|---|---|---|
| 1 | **Passive `ถูก / ได้รับการ` Translationese (`[DEFAULT]`)** | `en`: *"The letter was opened by him."* | `จดหมายถูกเปิดโดยเขา` (`ถูก` in Thai implies **negative/unfortunate** passive!) | `เขาเปิดจดหมายออกอ่าน` (Active Thai voice; reserve `ถูก` for bad events like `ถูกทำร้าย`, `ถูกหลอก`!) |
| 2 | **Modern `ครับ/ค่ะ` in Ancient Xianxia** | `zh` disciple: `师尊，弟子明白了。` | `"อาจารย์ครับ ผมเข้าใจแล้วครับ"` | `"ท่านอาจารย์ ศิษย์เข้าใจแล้วขอรับ"` |
| 3 | **`亿 -> พันล้าน` `10×` Error (`[HARD]`)** | `zh`: `两亿灵石` | `ศิลาวิญญาณสองพันล้านก้อน` | `ศิลาวิญญาณสองร้อยล้านก้อน` |
| 4 | **`คะ / ค่ะ` Tone Reversal** | Female dialogue question | `"คุณจะไปไหนค่ะ?"` | `"คุณจะไปไหนคะ?"` |
| 5 | **Classifier Omission / Mismatch (`ลักษณนาม`)** | `en`: *"Three swords and two elders"* | `สามดาบและสองผู้อาวุโส` (Word-order & classifier error!) | `กระบี่สามเล่มและผู้อาวุโสสองท่าน` (Noun + Number + Classifier: `เล่ม`, `ท่าน`, `คน`, `ตัว`, `เม็ด`, `ก้อน`!) |

- **Counter-Example (`[EXCEPTION]`):** `ถูก` passive IS natural and required for **adversative/unwanted actions** (`เขาถูกศัตรูลอบโจมตี` = *"he was ambushed by enemies"*). Do NOT ban `ถูก` mechanically!
- **Ambiguous Case:** English/Chinese `you` when a character speaks ambiguously between teasing and serious hierarchy — Thai pronouns force a choice (`เจ้า` vs `ท่าน`, `เธอ` vs `คุณ`), so verify speaker dynamics from `prev_scene` and `CAST_RELATIONS.json` before locking.

---

## 5. Source-Specific Pitfalls (`Source × th × Genre`)

- **From `zh`:** Leverage `หมื่น` (`万`) & `แสน` (`十万`) directly, guard `一亿 -> ร้อยล้าน` (NEVER `พันล้าน`!); lock Pinyin-Thai vs Teochew wuxia names; keep rich ancient pronouns (`ข้า/เจ้า/ท่าน/ข้าน้อย/ขอรับ/เจ้าค่ะ`) for xianxia/court; render `祂` with divine register (`พระองค์`).
- **From `ja`:** Map `役割語` (`俺/僕/私/わし`) and `敬語` effortlessly onto Thai's rich pronoun/particle layers (`ผม/ฉัน/ข้า/พี่/รุ่นพี่/ครับ/ค่ะ/ขอรับ`); decode *wasei-eigo* (`マンション` = อะพาร์ตเมนต์/คอนโด); preserve dual-meaning ruby.
- **From `ko`:** Map `반말/존댓말/하오체` and `형/오빠/누나/언니` smoothly onto `พี่/น้อง/กู-มึง/ผม-คุณ/ข้า-เจ้า`; separate `'...'` thoughts from `"..."` speech; guard `1억 -> ร้อยล้าน`; keep Murim terms consistent.
- **From `en`:** Strip English-calqued `ถูก/โดย` passives, `มัน` (*it*) overuse, and `ของ` (*of*) stacking; put **Noun + Number + Classifier (`ลักษณนาม`)** in proper Thai order; expand flat `I/you` via the directed `CAST_RELATIONS.json` matrix; map `1 billion -> หนึ่งพันล้าน`.

---

## 6. Target Verification Checklist (`W4`)

- [ ] Natural Thai clause spacing (`การเว้นวรรค`) preserved; `ๆ` spaced properly; `0` English periods tacked onto Thai prose.
- [ ] Pronoun tier (`ข้า/เจ้า/ท่าน/ขอรับ/เจ้าค่ะ` vs `ผม/ฉัน/คุณ/ครับ/ค่ะ` vs `ราชาศัพท์`) matches genre & directed pairs; `0` `คะ/ค่ะ` errors.
- [ ] `0` `亿/억 -> พันล้าน` errors; `หมื่น/แสน` & classifiers (`ลักษณนาม`) accurate.
- [ ] `ถูก` reserved for adversative passives; `0` mixed Pinyin/Teochew spellings for the same character.
