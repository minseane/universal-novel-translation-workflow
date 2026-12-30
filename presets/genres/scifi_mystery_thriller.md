# Genre Seed — Sci-Fi, Mystery, Forensic & Crime Thriller (`scifi_mystery_thriller`)

> **Scope:** Language-neutral genre seed for detective/whodunit fiction, police procedural, forensic crime, legal/psychological thriller, hard & soft science fiction, cyberpunk, and space opera. Read once at `NEW` (`Zero Live-Link`).
> **Rule Tiers:** `[HARD]` Mandatory invariant · `[DEFAULT]` High-confidence baseline · `[STYLE_OPTION]` Lock once at `NEW` · `[EXCEPTION]` Artistic-intent override.

---

## 1. Fair-Play Clue Preservation & Epistemic Precision (`[HARD]` Highest Priority!)

In mysteries, forensics, and hard sci-fi, **precision IS the plot** — a single slipped timestamp, flipped direction, leaked spoiler, or "smoothed" contradiction can ruin a 200-chapter puzzle:
- **`[HARD]` Anti-Disambiguation Law:** If the source intentionally withholds a suspect's gender, height, identity, or exact phrasing via neutral pronouns, shadowy wording, or a verbal pun, **the translation MUST preserve the exact same ambiguity!** (e.g., NEVER render `"a hooded figure in a dark raincoat"` as `"a man in a dark raincoat"`!)
- **`[HARD]` Anti-Rationalization Law (Do NOT "Fix" Witness Contradictions!):** If a witness gives a subtly inconsistent timestamp (`10:15` vs `10:20`) or contradicts an earlier physical clue, **preserve the discrepancy verbatim** — it is almost certainly an intentional alibi crack!
- **`[HARD]` Scene-Faithful Reveal Discipline:** Never leak future culprits, undercover identities, or twist explanations into translated prose or translator asides; internal `MASTER_GLOSSARY.json` and `CAST_RELATIONS.json` notes may record plot milestones and viewpoints so translators preserve each scene's exact ambiguity.
- **`[HARD]` Quantified Evidence & Modality Are Blocking:** Every timestamp, distance, left/right anatomy side, ante-mortem vs post-mortem wound distinction, weapon caliber, orbital metric, and epistemic hedge (`allegedly`, `probably`, `not necessarily`, `suspect` vs `culprit`) must match source 100%.

---

## 2. Tone, Institutional Register & Technical Terminology

- **`[DEFAULT]` Cool, Taut, Disciplined Prose:**
  - Autopsy scenes, crime-scene logs, interrogations, and technical engineering diagnostics demand crisp, clinical clarity — keep prose lean and unsentimental, avoiding melodramatic padding or mismatched humor.
  - Separate **official/institutional address** (`Inspector`, `Captain`, `Medical Examiner`, `Prosecutor`, `Suspect`, `Commander`, `Chief Engineer`) cleanly from private personal relationships (`A -> B` ≠ `B -> A`).
- **`[HARD]` Domain Terminology Verification (`W2`):**
  - *Forensics & Crime:* Lock authentic target-language medico-legal terms (`primary vs secondary crime scene`, `livor mortis`, `rigor mortis`, `algor mortis`, `defensive wounds`, `ante-mortem vs post-mortem injury`, `blunt-force vs sharp-force trauma`, `alibi`, `suspect` — NEVER prematurely translate `suspect` as `killer/culprit`!).
  - *Sci-Fi & Hard Tech:* Lock physics, orbital, biotech, AI, and military-scifi nomenclature (`light-year` vs `AU` vs `parsec`, `FTL`, `cryostasis`, `neural link`, `terraform`, ship classes) consistently across all batches — NEVER convert a fictional unit arbitrarily or mix metric/imperial inconsistently!

---

## 3. 3D Cross-Dimension Traps (`Source × Target × Genre`)

- **Target Detective Conventions (ANLP 2026 Finding!):** Respect target-language genre idioms rather than wooden dictionary glosses (e.g., in `en -> ja` detective climaxes, `"the real murderer"` is idiomatically `真犯人`, NOT stiff `本当の殺人者`!).
- **Grammatical Gender Traps on Masked Culprits (`ru`, `es`, `pt`, `fr`, `de`, `it`, `ar`, `hi`):** When translating a gender-hidden killer from `zh`/`ja`/`ko`/`en` (`singular they`) into gendered target languages, avoid forcing a binary pronoun by using neutral nouns (`the figure`, `the shadowed person`, `la silhouette`, `die Gestalt`, `фигура`) or passive/nominal clauses until the canonical reveal!
- **Evidentiality Superpower (`tr` `-miş`):** In Turkish crime scenes, distinguish direct witnessed events (`-di`) from forensic discoveries/deductions after the fact (`-miş`) intentionally!

---

## 4. Recurring Genre Failure Families & Counter-Examples

1. **Anatomical / Directional Inversion:** Swapping left/right carotid artery, entry vs exit wound, or clockwise vs counterclockwise — treat ANY spatial/temporal flip as a `Blocking` accuracy defect in `W4`!
2. **Hedge Erasure on Witness Testimony:** Turning `"I left around ten, maybe ten-ten, I'm not sure"` into `"I left at ten-ten"` destroys the detective's cross-examination!
3. **Premature `suspect -> murderer` Upgrade:** Calling an unconvicted `嫌疑人 / 容疑者 / 용의자` *"the killer"* in narrator prose spoils or corrupts procedural logic.
4. **Counter-Example (`[EXCEPTION]`):** When an untrained, panicked civilian witness gives **disjointed, rambling, slangy testimony**, keep their speech messy and colloquial — do NOT polish a frightened eyewitness into crisp police-report prose!
5. **Ambiguous Case:** Wordplay/homophone dying messages (`ja` kanji/kana clues, `zh` radical puzzles, `en` anagrams) — preserve the surface clue accurately; if untranslatable in target script, keep the essential structural clue and place a brief non-spoiling note ONLY in an external appendix/W4 report (never spoiling the deduction mid-paragraph!).

---

## 5. Concrete 3D Interaction Patterns (`Source × Target × Mystery/Sci-Fi`)

| Same Source Motif | Target A Rendering | Target B Rendering | Why the 3D Interaction Matters |
|---|---|---|---|
| `en` singular `they` masked culprit | `id` / `tr`: naturally gender-neutral `dia` / `o`! | `ru` / `ar` / `es` / `de`: use neutral noun (`фигура`, `الشخص المقنع`, `la figura`, `die Gestalt`) | Avoids spoiling culprit gender prematurely in obligatorily gendered target languages. |
| `en` climax `"the real murderer"` | `ja`: `真犯人` (genre-idiomatic, ANLP 2026!) | `vi`: `hung thủ thật sự` (never stale `người giết người thật`) | Target detective conventions beat dictionary glosses. |
| Witness hearsay vs verified forensic fact | `tr`: evidential `-miş` (deduced/heard) vs `-di` (witnessed) | `en` / `fr`: explicit hedges (`allegedly`, `around ten`, `semblait`) | Preserves exact evidentiary strength across cross-examinations. |

---

## 6. Verification Checklist (`W2` / `W4`)

- [ ] `100%` of timestamps, measurements, anatomical directions, ante/post-mortem clues, and sci-fi specs verified (`0` flips).
- [ ] `0` premature disambiguation of masked/hidden culprits (gender, identity, wordplay) and `0` "fixed" witness contradictions.
- [ ] `0` `suspect -> killer` errors; epistemic hedges (`maybe`, `apparently`, `around`) preserved verbatim.
- [ ] Forensic, legal, and sci-fi terminology 100% locked in `MASTER_GLOSSARY.json` with clear milestone and viewpoint notes where identities shift.
