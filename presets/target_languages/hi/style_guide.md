# Target Language Style Guide — Hindi (`hi`)

> **Authorities:** Central Hindi Directorate (केंद्रीय हिंदी निदेशालय — *देवनागरी लिपि तथा हिंदी वर्तनी का मानकीकरण*), Microsoft Hindi Localization Style Guide, Pratilipi & Indian literary publishing norms, and Unicode CLDR `hi`.
> **Rule Tiers:** `[HARD]` Mandatory invariant · `[DEFAULT]` High-confidence baseline · `[STYLE_OPTION]` Lock once at `NEW` · `[EXCEPTION]` Artistic-intent override.

---

## 1. Devanagari Typography, `Pūrṇa Virāma` (`।`) & Register Balance (`[HARD]`)

- **`[HARD]` Sentence-Ending `Pūrṇa Virāma` (`।`, U+0964 — Danda):**
  - Hindi prose sentences end with the **Devanagari danda (`।`)**, NEVER an English ASCII period `.` (`उसने तलवार उठाई।`, NOT `उसने तलवार उठाई.`!)! Keep `?`, `!`, `,`, `:`, `;`, and `...` standard.
  - Dialogue uses `"..."` (`“...”`), internal thoughts `'...'` or *italics*.
  - Lock numeral style once (`0-9` international digits — standard on Pratilipi & digital webnovels — vs Devanagari `०-९`); NEVER mix randomly!
- **Nuqta (`़`) & Chandrabindu (`ँ`) vs Anusvara (`ं`) (`[DEFAULT]`):** Preserve standard spellings (`ज़्यादा`, `सिर्फ़`, `काफ़ी`, `हँसना`, `आँख`) consistently per Central Hindi Directorate rules.
- **`[STYLE_OPTION]` Lexical Register Spectrum (Tatsama Sanskritized vs Hindustani Everyday):**
  - *Xianxia / Mythology / Historical / Court:* Higher **Tatsama (Sanskrit-derived)** literary register (`गुरुदेव`, `साधना`, `आध्यात्मिक ऊर्जा`, `सम्प्रदाय`, `महाराज`, `दैवीय`) fits martial/cultivation epic scale naturally!
  - *Modern Urban / Romance / Detective / Light Novel:* Natural **Hindustani** conversational Hindi (`कहानी`, `वक्त`, `ख़बर`, `दोस्त`, `इंतज़ार`, natural code-mixed modern tech terms in Devanagari like `फ़ोन`, `हंटर`, `डंजन`) — avoid stiff government-notice Sanskritization (`विद्युत-संचार यंत्र` for *phone*!).

---

## 2. Three-Tier Pronoun Hierarchy (`तू / तुम / आप`) & Ergative Gender Agreement (`[HARD]`)

Hindi has a strict **3-tier social pronoun ladder** AND **split-ergative (`ने`) gender agreement** that trips LLMs relentlessly:

| Tier | Pronoun | Verb Agreement | Social Usage & Shift Triggers |
|---|---|---|---|
| **1. Intimate / Contemptuous** | **`तू`** (`तेरा`, `तुझे`) | 2nd singular (`तू जा`, `तू कहता है`) | Very close childhood friends, young children, God in devotion, OR **sharp hostility/insult between enemies**! |
| **2. Familiar / Peer / Junior** | **`तुम`** (`तुम्हारा`, `तुम्हें`) | 2nd plural-form (`तुम जाओ`, `तुम कहते हो`) | Peers, friends, romantic partners, elders to juniors, standard modern warm address. |
| **3. Respectful / Formal** | **`आप`** (`आपका`, `आपको`) | 3rd plural-form (`आप जाइए`, `आप कहते हैं`) | Elders, masters (`गुरुजी`), strangers, superiors, nobles, formal distance (`वरिष्ठ भाई`, `स्वामी`). |

- **`[HARD]` Gendered Verbs & Split-Ergative `ने` Agreement (`inflected: true`):**
  - Hindi verbs inflect for **gender AND number** (`वह गया / वह गई`, `वह कहता था / वह कहती थी`). Check agreement early. Record gender only when supported. Preserve intended ambiguity.
  - **CRITICAL Ergative `ने` Trap (`[HARD]`):** In perfective transitive sentences with postposition **`ने`**, the verb agrees with the **DIRECT OBJECT's gender/number**, NOT the subject's!
    - `लड़के ने किताब पढ़ी।` (Boy read the book -> `पढ़ी` is **feminine** because `किताब` [book] is feminine, even though the boy is male!)
    - `लड़की ने पत्र लिखा।` (Girl wrote the letter -> `लिखा` is **masculine** because `पत्र` [letter] is masculine!)
    - When the object takes **`को`**, the verb defaults to masculine singular (`उसने लड़की को देखा।`).
  - **Oblique Case Before Postpositions (`में, पर, को, से, का/के/की`):** Nouns, pronouns, and adjectives shift to oblique form (`लड़का -> लड़के ने`, `कमरा -> कमरे में`, `बड़ा दरवाज़ा -> बड़े दरवाज़े पर`).

---

## 3. The Indian Numbering System (`लाख / करोड़ / अरब` — `[HARD]` Unique Scale Trap!)

Hindi uses the **Indian numbering system** (`1,00,000` = `1 लाख`, `1,00,00,000` = `1 करोड़`), which differs from BOTH CJK (`万/亿`) AND Western (`million/billion`) groupings!

| Source Value | Exact Value | WRONG AI Output | CORRECT Hindi (`hi`) |
|---|---|---|---|
| `一万 / 1万 / 1만` | `10,000` | `एक लाख` (`10×` too big!) | **`दस हज़ार` (`10,000`)** |
| `十万 / 10万 / 10만` | `100,000` | `दस हज़ार` | **`एक लाख` (`1,00,000`)** |
| **`一亿 / 1億 / 1억`** | **`100,000,000`** | **`एक अरब` (`10×` error!) or `एक करोड़` (`10×` too small!)** | **`दस करोड़` (`10 करोड़`)**! |
| `十亿 / 1 billion` (`en`) | `1,000,000,000` | `एक करोड़` or `दस करोड़` | **`एक अरब` (`100 करोड़`)**! |

- **`[HARD]` Memorize the Anchor:** **`1 करोड़ = 10 million = 1,000万`**, therefore **`1亿 = 10 करोड़`** (NEVER `1 अरब` and NEVER `1 करोड़`!)!

---

## 4. Hindi AI-TL Failure Catalog (`* -> hi`)

| # | Failure Mode | Source Trigger | Bad AI Output | Natural Literary `hi` |
|---|---|---|---|---|
| 1 | **ASCII Period `.` Instead of Danda `।` (`[HARD]`)** | Any Hindi sentence | `उसने दरवाज़ा खोला.` | `उसने दरवाज़ा खोला।` |
| 2 | **`亿 -> अरब` or `करोड़` `10×` Error (`[HARD]`)** | `zh`: `三亿灵石` | `तीन अरब आध्यात्मिक पत्थर` (`3×10^9`) / `तीन करोड़` (`3×10^7`) | **`तीस करोड़ आध्यात्मिक पत्थर`** (`3×10^8`!) |
| 3 | **Broken Ergative `ने` Verb Gender (`[HARD]`)** | Male character draws a sword (`तलवार` = fem.) | `उसने तलवार खींचा।` (Wrong masc. verb!) | `उसने तलवार खींची।` (Fem. agrees with `तलवार`!) |
| 4 | **Robotic `किया गया` Passive & Over-Formal `आप`** | `en`: *"The door was kicked open by him."* + enemy taunt | `दरवाज़ा उसके द्वारा लात मारकर खोला गया। "आप मूर्ख हैं!"` | `उसने लात मारकर दरवाज़ा खोल दिया। "तू मूर्ख है!"` / `"तुम मूर्ख हो!"` |
| 5 | **Wrong Reflexive Possessive `अपना`** | `en`: *"He grabbed his own sword."* | `उसने उसकी तलवार पकड़ी।` (Means **someone else's** sword!) | `उसने अपनी तलवार पकड़ी।` (MUST use reflexive `अपना/अपनी/अपने`!) |

- **Counter-Example (`[EXCEPTION]`):** In Hindi, **honorific plural** uses masculine plural verbs even for a single respected person (`गुरुजी पधारे हैं`, `पिताजी आए थे`) — NEVER "correct" an honorific plural verb down to singular `गुरुजी आया` (which sounds shockingly disrespectful!).
- **Ambiguous Case:** English/Chinese `"his sword"` — `अपनी तलवार` means the **subject's own** sword, whereas `उसकी तलवार` means **another person's** sword! Always verify ownership before choosing `अपना` vs `उसका`.

---

## 5. Source-Specific Pitfalls (`Source × hi × Genre`)

- **From `zh`:** Guard **`1亿 -> दस करोड़`** (NEVER `अरब` or `करोड़`!), **`10万 -> एक लाख`**, **`1万 -> दस हज़ार`**; leverage Sanskritized Tatsama cultivation terms naturally for xianxia (`साधना`, `स्वर्ण क्रोड`, `सम्प्रदाय`, `प्राण ऊर्जा`) while keeping modern urban prose crisp Hindustani; render `祂` with honorific plural + reverential `वे / प्रभु / महादेवता`.
- **From `ja`:** Hindi and Japanese share **SOV + postpositions** — preserve clean natural clause order; map `役割語` and `敬語/タメ口` smoothly onto `तू / तुम / आप` + honorific plural; preserve dual-meaning ruby twists; decode *wasei-eigo* (`マンション` = अपार्टमेंट, NOT महल!).
- **From `ko`:** Like `ja`, Korean shares SOV + postpositions! Separate `'...'` thoughts from `"..."` speech; guard **`1억 -> दस करोड़`**; map `반말 / 해요체 / 하십시오체 / 하오체` cleanly onto `तू / तुम / आप` + literary martial Hindi for Murim.
- **From `en`:** Invert SVO to natural SOV; replace `के द्वारा ... किया गया` (*by ... was done*) passives with active Hindi verbs; enforce reflexive `अपना` vs `उसका`; map `1 billion -> एक अरब` (`100 करोड़`); expand flat `I/you` onto directed `तू / तुम / आप` pairs; lock Devanagari spellings of Western names (`आर्थर`, `एलेना`).

---

## 6. Target Verification Checklist (`W4`)

- [ ] `100%` sentence endings use Devanagari danda `।` (`0` stray ASCII periods on Hindi prose); consistent digit script (`0-9` vs `०-९`).
- [ ] `0` Indian-scale `10×` errors (`1万 = दस हज़ार`, `10万 = एक लाख`, **`1亿/1억 = दस करोड़`**, `1 billion = एक अरब`).
- [ ] Ergative `ने` object-gender agreement, reflexive `अपना` vs `उसका`, and honorific plural verbs verified `100%`.
- [ ] `तू / तुम / आप` directed pairs consistent; register matches genre (Tatsama xianxia vs natural Hindustani urban).
