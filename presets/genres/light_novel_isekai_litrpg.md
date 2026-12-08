# Genre Seed — Light Novel, Isekai, LitRPG, Hunter & System (`light_novel_isekai_litrpg`)

> **Scope:** Language-neutral genre seed for Japanese Light Novels, Isekai, LitRPG / GameLit, Korean Hunter/Gate/Tower/Regression fiction, Chinese System / VRMMO / Esports / Fanfic / Fourth-Calamity (*Đệ Tứ Thiên Tai*), and Livestream/Forum-integrated fantasy. Read once at `/new` (`Zero Live-Link`).
> **Rule Tiers:** `[HARD]` Mandatory invariant · `[DEFAULT]` High-confidence baseline · `[STYLE_OPTION]` Lock once at `/new` · `[EXCEPTION]` Artistic-intent override.

---

## 1. Multi-Channel Separation (`[HARD]` Core Architectural Invariant!)

Modern game/system novels weave **distinct text channels** inside the same chapter. Flattening them destroys comedic timing, mechanics, and plot reality:

| Channel | Typical Source Markers | Preservation Rule |
|---|---|---|
| **1. System / UI / Stat Sheet** | `[...]`, `【...】`, `<...>`, HTML `<table>`, `叮！`/`[띠링!]` | `[HARD]` Keep exact numeric values, stat labels, cooldowns, ranks (`F–SSS`), and clean bracket/table structure. NEVER "poeticize" system logs! |
| **2. Forum / Chat / Livestream Danmu** | `1L/2L`, `ㅋㅋㅋ`, `草`, `弹幕`, `헌터넷` | `[DEFAULT]` Fast, punchy, colloquial internet cadence matching the target language's gamer/forum voice — NEVER render chat threads in formal literary prose! |
| **3. Spoken Dialogue vs Thought / Telepathy** | `「...」` vs `『...』` (`ja`), `"..."` vs `'...'` (`ko`), quotes vs *italics* (`en`) | `[HARD]` Preserve the boundary between spoken words, silent inner `ツッコミ` / snark, and telepathic/system broadcasts! |
| **4. In-Game / PV / Simulation vs Real World** | Game quests, trailers, dream dungeons | `[HARD]` Keep narrative ontology clear — do NOT treat an in-game death or promotional trailer event as a real-world death! |

---

## 2. Terminology, RPG Stats & IP Canon Discipline

- **`[STYLE_OPTION]` RPG Abbreviation & Loanword Lock (3D `Source × Target × Genre`):**
  - Lock ONCE at `/new` whether universal gaming tags (`HP`, `MP`, `EXP`, `STR/AGI/INT`, `DPS`, `AoE`, `Cooldown/CD`, `Boss`, `NPC`, `Guild`, `Hunter`, `Dungeon`, `Gacha`, `SSR`, tier/upgrade ratios) stay international or localize into the target language (`Sức mạnh`, `力量`, `Сила`, `هجوم`).
- **`[HARD]` Stat-Table & Numeric Continuity:** Never "rebalance" author stats, drop a zero, or corrupt `万/億/억/W` game-economy figures! Verify every column alignment when extracting HTML `<table>` blocks from web/EPUB sources.
- **`[HARD]` Canon IP vs Parody / Nickname Layers:** For fanfiction or ACG crossovers, verify official target-language localized IP names at `W2`, while **preserving affectionate community nicknames and intentional copyright-dodging parodies** rather than overwriting them with stiff official titles!

---

## 3. Pacing, Comedy, Honorifics & Dual-Layer Devices

- **`[DEFAULT]` Light-Novel / Mobile Webnovel Rhythm:** Respect short 1-line comedic beats, rapid-fire banter (`ボケ/ツッコミ`), and solo cliffhanger lines (`[Level Up!]`, `He died.`). Do NOT fuse crisp dialogue exchanges into heavy literary blocks!
- **`[HARD]` Dual-Layer Ruby & Meta-Linguistic Wordplay (`ja` / `zh` / `ko`):** Watch for kanji+furigana skill names (`｜絶望の一撃《ラスト・ホープ》` — literal meaning vs chanted attack name!) and embedded pop-culture/song/anime allusions. Consult `ruby_policy` so the hidden layer is never silently deleted.
- **`[STYLE_OPTION]` Honorific Policy:** Lock `retain_suffix` (`-san/-senpai/-nim`) vs `localize` vs `adaptive_hybrid` once at `/new` and enforce 100% across all chapters.

---

## 4. Recurring Genre Failure Families & Counter-Examples

1. **System Box / Skill Name Drift:** Translating `[Shadow Step]` as `[Bước Bóng Tối]` in Ch. 3 and `[Ảnh Bộ]` in Ch. 18 — lock ALL recurring skills, titles, and passive traits in `MASTER_GLOSSARY.json` (`longest-match first`).
2. **Slang vs Literal Polysemy (`Branch C`):** Gaming terms that double as ordinary words (`broken` / `有毒` / `破防` / `tank` / `carry` / `farming`) — render as gamer slang in chat/commentary, and as **literal combat/physical meaning** inside battle logs (`[EXCEPTION]`: *"defense broken"* in a combat log is NOT *"salty/triggered"*!).
3. **Player Usernames Colliding With Prose:** Player handles shaped like ordinary nouns (*"Beef Noodles"*, *"Calculus"*, *"Unemployed"*) MUST go in `W4_WATCHLIST` (`Branch C`), NEVER global lock!
4. **Counter-Example (`[EXCEPTION]`):** If a System or Constellation speaks with a **snarky, sarcastic, or glitchy personality**, preserve its quirky voice — do NOT force every system into robotic monotone!
5. **Ambiguous Case:** Character speaking in two realities in the same scene (roleplaying an archaic sovereign to NPCs while whispering modern gamer slang to party members) — maintain dual register cleanly per addressee!

---

## 5. Concrete 3D Interaction Patterns (`Source × Target × LN/LitRPG`)

| Same Source Motif | Target A Rendering | Target B Rendering | Why the 3D Interaction Matters |
|---|---|---|---|
| `ja` dual ruby `｜絶望の一撃《ラスト・ホープ》` | `en`: preserve both layers per `ruby_policy` (e.g., *Last Hope* with context/gloss) | `vi`: keep impact of ironical title without clumsy mid-sentence footnotes | Blind ruby stripping erases the author's hidden subversion! |
| `ko` `'...'` snarky thought + `[알림]` box | `en` / `es` / `fr`: *italics* for thought, `[...]` for system | `zh` / `ja`: `（...）` or unquoted interiority + `【...】` / `『...』` | Scripts without true italics (`zh/ja/ko/th/ar/hi`) need explicit bracket/punctuation channel separation! |
| `en` web/EPUB HTML `<table>` stat sheet | `ru` / `de`: watch long compound stat names not breaking column width | `ar`: preserve RTL label-value order cleanly | Broken tables scramble HP/MP/Level values silently. |

---

## 6. Verification Checklist (`W2` / `W4`)

- [ ] `100%` of stat values, levels, cooldowns, currencies, and table columns match source (`0` shifted cells or `10×` errors).
- [ ] System UI, forum/chat banter, internal thoughts, and main narration visually and tonally distinct.
- [ ] Locked skill/item/class/IP names consistent (`0` drift); intentional nicknames and parodies preserved.
- [ ] Dual-meaning ruby (`ja`), `'...'` thoughts (`ko`), and slang vs literal combat terms (`Branch C`) audited.
