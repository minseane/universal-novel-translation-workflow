# Genre Seed — Generic Literary Prose & Hybrid Rule-Breaker (`generic_prose`)

> **Scope:** Language-neutral baseline seed for literary fiction, general drama, experimental/meta-fiction, unreliable narrators, multi-world/quick-transmigration (*快穿 / 诸天*), and hybrid genre-bending works that intentionally defy fixed conventions. Read once at `NEW` (`Zero Live-Link`).
> **Rule Tiers:** `[HARD]` Mandatory invariant · `[DEFAULT]` High-confidence baseline · `[STYLE_OPTION]` Lock once at `NEW` · `[EXCEPTION]` Artistic-intent override.

---

## 1. Core Principle: Observed Text Beats Genre Labels (`[HARD]`)

When a novel spans literary fiction, satire, or deliberately hybridizes opposing genres, applying a generic "average smooth voice" is the worst possible failure:
- **`[HARD]` Transition-Point Sampling at `NEW`:** Open real scenes at the beginning, middle, voice/arc transition points, and ending (reading short sources in full per `NEW.md`) to distinguish **scene-by-scene** voice shifts from **arc-by-arc** world switches.
- **`[HARD]` Register Partitioning Across Authority Files:** Record **register-shift cues** and permitted vs. forbidden bleed-through boundaries in `CANON_STYLE.md`, keep names and scope in `MASTER_GLOSSARY.json`, directed pronouns in `CAST_RELATIONS.json`, and traps/counterexamples in `DOMAIN_ERRORS_AND_LORE.md` (do not force rigid tables into Canon or spawn separate per-world files).
- **`[DEFAULT]` Long-Arc Cold-Shelf Consultation (`W2`):** Never bloat `CANON_STYLE.md` at Chapter 1 with rules for future arcs that have not occurred yet. When a later batch enters a new genre world (forensics, court intrigue, cosmic horror), consult the corresponding genre preset in `presets/genres/` **read-only on demand at `W2`** and commit a scoped update.

---

## 2. Literary Fidelity, Authorial Rhythm & Artistic Intent (`MQM / LITEVAL` Core)

Grounded in *Literary Translation Standards* and WMT23/24 / LITEVAL document-level studies:
- **`[HARD]` Four-Layer Priority Stack:**
  1. **Semantic & Logical Fidelity:** Agent/patient roles, chronology, polarity/negation, conditionals, exact epistemic certainty (*maybe* ≠ *probably* ≠ *certainly*; *she thought* ≠ *she knew* ≠ *she wanted to believe*).
  2. **Completeness & Subtext:** Zero omitted beats, zero added explanations, zero spoilers, zero moralizing censorship of dark or ambiguous character psychology.
  3. **Voice, Motif & Terminology Consistency:** Preserve recurring lexical motifs (e.g., a recurring gaze verb, color, or weather image across chapters!), character verbal tics, and locked `MASTER_GLOSSARY.json` entities.
  4. **Idiomatic Target Cadence:** Natural, vivid prose in the target language that matches the author's sentence length, emotional temperature, and musicality — NOT one homogenized "AI literary polish"!
- **`[EXCEPTION]` Preserve Deliberate Roughness, Ambiguity & Unreliable Narration:**
  - **Do NOT "improve" an author's deliberate style:** Terse noir fragments, awkward teenage rambling, drunk slurring, pompous academic windiness, deadpan sarcasm, or an unreliable narrator's evasive self-contradictions are **literary craft, NOT bugs to sanitize**!
  - **Do NOT flatten tonal whiplash:** When a comic paragraph snaps abruptly into grief or terror on a single stark line, honor the abrupt cut!

---

## 3. Resolving 3D Cross-Dimension Conflicts (`Source × Target × Genre`)

When rules across dimensions pull in opposite directions inside one sentence, resolve strictly in this precedence order:
1. **Local Scene Meaning & Artistic Intent** (truth of what happens + what the author is doing literarily: irony, motif, clue, parody).
2. **Speaker & Channel Identity** (who speaks, to whom, in what channel: dialogue vs thought vs letter vs UI).
3. **Project Authority Locks** (`MASTER_GLOSSARY.json`, `NEGATIVE_KEEP.jsonl`, `POSTED` continuity, `CANON_STYLE.md`).
4. **Target Language Hard Invariants** (script, RTL, valid punctuation/orthography, numeric scale accuracy, grammatical agreement).
5. **Primary Genre Baseline** (sets narration tone) + **Secondary Mixins** (contribute domain lexicon & QA traps ONLY where attested in the current batch!).

---

## 4. Recurring Literary Failure Families & Counter-Examples

1. **Fluency Masking Comprehension Failure (Frontier LN Study 2026):** Grammatically smooth prose that silently breaks a cross-segment motif, misses an allusion, or translates a mocking joke straight-faced.
2. **Voice Homogenization:** Every character — child, cynical veteran, shy scholar, ruthless monarch — ends up sounding identically articulate and polite.
3. **Over-Domestication vs Stiff Foreignization:** Erasing every cultural marker into bland generic Western/modern phrasing OR leaving incomprehensible literalisms with intrusive `(Translator's note: ...)` shoved into prose.
4. **Counter-Example (`[EXCEPTION]`):** Intentional repetition (litanies, panic loops, rhetorical anaphora *"He ran. He ran. He ran."*) MUST be preserved verbatim — verify against source before flagging as an AI repetition loop!
5. **Ambiguous Case:** Multi-meaning puns, chapter titles, or epigraphs with two simultaneous readings — prioritize the plot-bearing meaning in prose and document any lost secondary resonance cleanly in the `W4` review log rather than breaking immersion with inline brackets.

---

## 5. Verification Checklist (`W2` / `W4`)

- [ ] Every character and narrative layer maintains an audibly distinct voice (`0` homogenized AI essay prose).
- [ ] Epistemic modality (*thought* vs *knew*, *perhaps* vs *certainly*), recurring motifs, and intentional ambiguity preserved 100%.
- [ ] Hybrid/multi-arc transitions honor register partitioning (`0` cross-layer tone leaks) and arc-scoped glossary boundaries.
- [ ] Deliberate fragments, unreliable-narrator quirks, and intentional repetition protected from mechanical over-polishing (`[EXCEPTION]`).
