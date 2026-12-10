# Canon Style Sheet (`novels/_template/CANON_STYLE.md`)

> Seeded once at `/new` from observed source text + user choices + 3D presets. Observed `Source` evidence always overrides preset defaults.

## S01 — Voice, Register & Pair-Wise Pronoun Matrix
- Preserve narrator cadence, character sociolects, and intentional register shifts.
- Do not flatten rough, archaic, terse, or idiosyncratic dialogue into generic polished prose.
- Respect multi-interlocutor isolation: track who addresses whom inside group scenes and honor shift-triggers cleanly.
- **Explicit Shift-Trigger Rule (Zero Silent Drift):** A locked character pair's addressing/pronouns may shift ONLY at a documented `Chapter Range` milestone below or when the source text depicts an explicit relationship shift, emotional escalation/sarcasm, disguise/identity reveal, or public-vs-private register switch — never silently drift mid-scene or mid-chapter.

| Speaker | Addressee | Chapter Range | Self-Reference | Address Form | Shift Trigger / Context |
|---|---|---|---|---|---|
| *(Narrator)* | *(Reader)* | `C1+` | — | — | Baseline narrative tense & register |

## S02 — Terminology, Proper Nouns & Two-Tier Capitalization
- Locked glossary entries in `MASTER_GLOSSARY.json` govern recurring names, titles, places, and skills.
- **Two-Tier Latin Capitalization Rule (W2 / W3 / W4):**
  1. **Sentence / Paragraph Start:** Always capitalize the first letter at paragraph start, sentence start (after `. ! ? …`), and immediately after opening dialogue quotes (`“`, `‘`, `"`, `«`, `(`), even for lowercase-prefixed terms.
  2. **Mid-Sentence Classification (W2):** (a) Official Proper Nouns & Formal Titles -> `Title Case`; (b) Fixed Nicknames used in place of a proper name -> Capitalized; (c) Ordinary Honorific Prefix + Proper Name -> lowercase prefix mid-sentence, capitalized at sentence start.

## S03 — Punctuation, Brackets & Formatting
- Standardize stray fullwidth punctuation, fullwidth ellipsis (`……` -> `...`), stray inner/outer bracket spaces, and unusual whitespace (`\u3000`, `\u2003`, `\u00a0`, double ASCII spaces) according to `NOVEL_PROFILE.json#effective_config.punctuation_policy`.
- Default: convert fullwidth lenticular brackets `【...】` to `[...]` unless `preserve_fullwidth_lenticular_brackets: true`.
- Avoid spamming em dashes (`—`); reserve them for genuine interruptions or dramatic cuts, preferring commas, colons, ellipses, or clean sentence breaks.

## S04 — Protected Choices & Selective Edit Discipline
- **Protected Choices:** List intentional stylistic quirks (fragments, repetition, intentional dialect, unusual formatting) below so W4/W5 reviewers never "smooth them out":
  - *(None locked yet — populate from observed source evidence at `/new` or W4.)*
- **Ambiguity Flag (`❓`):** Mark any proposed semantic edit that could plausibly shift author intent with `❓` and escalate to the operator rather than silently rewriting.

## S05 — Target-Language Prose & Cultural Handling
- Prefer accuracy > terminology > naturalness > voice > pragmatic nuance > cultural fit.
- Follow the 4-step idiom ladder: natural target idiom -> clear paraphrase -> retain vivid image with minimal gloss when plot-critical -> never invent fake idioms.
- Never alter modality/certainty hedges (e.g., "perhaps", "almost", "not necessarily") or invent missing text where source OCR was truncated.
