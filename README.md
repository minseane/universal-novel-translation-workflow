<div align="center">

# Universal Novel Translation Workflow (`UNTW`)

**Translate long-form novels (`100` to `5,000+` chapters) with AI — without losing character names, pronouns, tone, or your own manual edits.**

*A free, open-source, multi-language translation workflow and zero-dependency Python quality toolkit that works inside whichever AI coding assistant you already use — local-first, crash-safe, and free of vendor lock-in.*

[![CI](https://img.shields.io/github/actions/workflow/status/minseane/universal-novel-translation-workflow/ci.yml?style=flat-square&label=CI)](https://github.com/minseane/universal-novel-translation-workflow/actions/workflows/ci.yml)
![Python 3.11–3.15](https://img.shields.io/badge/Python-3.11%E2%80%933.15%20stdlib-3776AB?style=flat-square&logo=python&logoColor=white)
![Zero Dependencies](https://img.shields.io/badge/Dependencies-Zero-2EA44F?style=flat-square)
![OS: Windows · macOS · Linux](https://img.shields.io/badge/OS-Windows%20%7C%20macOS%20%7C%20Linux-555555?style=flat-square)
![License: AGPL-3.0-only](https://img.shields.io/badge/License-AGPL--3.0--only-blue?style=flat-square)

[Why UNTW?](#-why-untw) · [How It Works](#-how-it-works-in-4-simple-steps) · [Two Ways to Translate](#-two-ways-to-translate-switch-anytime) · [Quick Start](#-quick-start-60-seconds) · [Chat Commands](#-everyday-chat-commands) · [FAQ](#-faq) · [Operator Guide](START_HERE.md)

</div>

<p align="center">
  <img alt="Universal Novel Translation Workflow Pipeline: Source Cleanup, Glossary and Character Locking, Flexible Translation, Quality Review, and Publishing" src="assets/untw-workflow-hero.svg" width="100%" />
</p>

```bash
$ python -B tools/lint_harness.py --strict
lint_harness: PASS (strict)
```

---

## 💡 Why UNTW?

If you have ever tried translating a 500-chapter webnovel or light novel with AI, you already know where things break:

- **Names drift silently:** Chapter 12 calls a sword *Azure Edge*; Chapter 87 calls it *Blue Blade*.
- **Pronouns and voice fall apart:** Two rivals suddenly switch from cold formality to casual slang — or subjectless Chinese/Japanese/Korean dialogue flips a character's gender mid-scene.
- **Messy source files corrupt your draft:** Scraped e-books (`.epub`), Word files (`.docx`), legacy text encodings, broken line endings, or font-obfuscated characters silently drop paragraphs.
- **AI "fixes" undo your hard work:** You polish a chapter by hand, and the next automated review overwrites your edits — or worse, modifies chapters you already published.
- **Tool lock-in and wasted quotas:** You get stuck inside one translator app, or an AI rate limit forces you to re-translate chapters you already finished.

**UNTW** solves these problems without forcing you into a new paid app or heavy framework. It is a **pure Python 3.11–3.15 standard-library toolkit (`0` third-party packages to install)** that wraps whichever AI coding editor you already use — **Antigravity, Claude Code, Codex CLI, Cursor, OpenCode, or VS Code with GitHub Copilot**. You talk to your AI assistant in your own language; UNTW handles the safety checks, term locks, file integrity, and e-book export behind the scenes.

| Everyday Long-Novel Translation Pain | How UNTW Protects Your Book |
| :--- | :--- |
| Character names, skills, and genders drift across hundreds of chapters | Keeps one locked glossary per novel, automatically injects a **Character Gender Guide** into every batch, and tracks **pair-wise pronoun rules** (how Character A addresses Character B, including relationship changes by chapter). |
| Dirty scraped e-books (`.epub`), Word files (`.docx`), or legacy CJK encodings break paragraphs | Safely detects encodings (`UTF-8`, `GB18030`, `CP932`, `CP949`), preserves LitRPG (role-playing game) stat tables and scene breaks, handles Japanese Ruby furigana, and stops immediately if font-obfuscated characters would cause guesswork. |
| Locked into one translation tool or spending too much on API calls | Supports **both** external batch translation apps (*TranslateBooksWithLLMs, AiNiee, LinguaGacha, GalTransl, CSV/Markdown, or your own JSON format*) **and** direct translation inside your AI assistant — switch freely before `RAW0` intake or on any batch, while keeping independent QA lean (`1` continuous reviewer by default, hard cap `<= 2`). |
| Automated review overwrites your manual edits or already-published chapters | Remembers every sentence you edit by hand (`/save-edits`), locks published chapters, uses crash-safe **Write-Ahead Logging** (so interrupted saves never corrupt files), enforces fail-closed workspace path boundaries, and presents readable 2-tier gate reports (`/w4` `render-gate-report`) with full original/edited diffs. |
| AI rate limits or context resets lose progress and repeat finished work | **Resume-First Recovery** checks active sessions, prior transcripts, and completed disk chunks before re-running anything — never re-translating finished chapters. |
| Private manuscripts accidentally uploaded to the cloud | **Local-First by default.** Your novels stay in git-ignored `novels/`; optional cloud tools require an explicit per-novel consent file before any upload. |

---

## 🔄 How It Works in 4 Simple Steps

You never have to memorize terminal commands — just chat naturally with your AI assistant:

| Step | What Happens | What You Get |
| :--- | :--- | :--- |
| **1. Prepare Your Book** (`/new`, `/clean-source`, `/w1`) | UNTW checks your raw file (`.txt`, `.md`, `.epub`, `.docx`), detects chapters and encoding issues, supports **adopting ongoing existing translations**, and sets up tailored 3D presets across **`4` source languages** (`zh`, `ja`, `ko`, `en`), **`16` target languages** (LTR & RTL), **`7` genres**, or your own custom user presets. | Clean, lossless source text and an exact chapter map — with zero dropped lines. |
| **2. Lock Terms & Style** (`/w2`) | Scans upcoming chapters for new characters, places, factions, skills, and pronoun pairs with paginated lookup (`glossary-query`), then asks you to approve only what is new or ambiguous. | Locked per-novel glossary, Character Gender Guide, and clean style brief ready for translation. |
| **3. Translate Your Way** (`/w3` or External App) | Translate big batches (`500–5,000+` chapters) in your favorite external translation app, **or** let your AI assistant translate chunk by chunk directly inside the editor with automated 8-script and language validation. | Consistent draft chapters with automatic recovery if a rate limit interrupts mid-batch. |
| **4. Review, Polish & Publish** (`/w4`, `/w5`, `/w6`) | Runs fast automated checks (untranslated text, broken punctuation, number-scale slips like `1亿 = 100 million` vs `1 billion`, banned old terms) plus continuous fresh-context independent review (`<= 2` max concurrent), protects your manual edits, supports controlled opt-in preset refreshes, and exports clean **TXT**, **Markdown**, or validated LTR/RTL **EPUB 3** e-books. | Publication-ready chapters, a spoiler-free character wiki (`/wiki`), and smarter rules for your next batch. |

---

## 🔀 Two Ways to Translate (Switch Anytime)

- **Option A — Use Your Favorite External Translation App** *(best for `500–5,000+` chapters with API keys)*:
  UNTW prepares clean sources, locked glossaries, Character Gender Guides, and style briefs for **TranslateBooksWithLLMs**, **AiNiee**, **LinguaGacha**, **GalTransl**, **Generic CSV/Markdown**, or any custom format described in a simple JSON file — zero background daemons, zero vendor lock-in.
- **Option B — Translate Directly Inside Your AI Assistant** *(best for pilots, short-to-medium batches, or editor subscriptions)*:
  Translates in overlapping scene windows so pacing and dialogue stay natural, saves progress per chunk, resumes safely after quota pauses, and hands off to a fresh-context reviewer so the AI never grades its own draft blindly.

You can switch between Option A and Option B on any batch without setting up your novel again.

---

## ⚡ Quick Start (60 Seconds)

**Requirement:** Python `3.11–3.15` (standard library only — **no `pip install` needed**).

```bash
git clone https://github.com/minseane/universal-novel-translation-workflow.git
cd universal-novel-translation-workflow
python -B untw.py --help
python -B tools/lint_harness.py --strict
```

Now open this folder in **any AI coding editor** (*Antigravity, Claude Code, Codex CLI, Cursor, OpenCode, or VS Code / GitHub Copilot*) and type:

```text
/new
```

Your AI assistant replies in **your language**, asks a few quick questions about your novel and source file, and walks you through every step with clear defaults. See **[START_HERE.md](START_HERE.md)** for a complete beginner walkthrough.

---

## 💬 Everyday Chat Commands

Just write in plain language — or use these short slash commands anytime:

| Command | What It Does |
| :--- | :--- |
| `/new` | Set up a new novel, inspect your raw file, and pick language + genre presets once. |
| `/clean-source` | Preview and clean messy webnovel formatting safely (stops if too much text would be removed). |
| `/w1` | Lock a chapter range for your next batch and verify lossless source mapping. |
| `/w2` | Find new characters/terms, confirm translations with you, and export glossary files for your translator. |
| `/w3` | Translate directly inside your AI assistant chunk by chunk (or resume interrupted chunks). |
| `/w4` | Run automated anomaly radar + fresh-context AI proofreading and fix errors safely. |
| `/w5` | Lock published chapters and export clean **TXT**, **Markdown**, **EPUB 3**, or custom split files. |
| `/w6` | Capture recurring lessons so future chapters avoid the same mistakes (with automatic history archiving). |
| `/compare` | Open a side-by-side comparison of `[Source] / [Raw Draft] / [Edited Draft]` in terminal or local HTML. |
| `/save-edits` | Lock manual edits you made in your text editor so AI reviewers never undo them. |
| `/wiki` | Generate a spoiler-free character & terminology wiki up to any chapter number. |
| `/level` | Adjust how detailed the AI's explanations are (`beginner`, `standard`, `veteran`, or `off`). |
| `/upgrade` | Pull new UNTW updates safely without touching your novels or personal settings (see [UPGRADE.md](UPGRADE.md)). |

---

## ❓ FAQ

- **Which AI model or editor do I need?**
  Any model and any AI coding editor you already use. UNTW is 100% model-neutral and includes synchronized agent files for **Antigravity, Claude Code, Codex CLI, Cursor, OpenCode, and GitHub Copilot**.
- **Will my private drafts or novels ever be uploaded or pushed to GitHub?**
  No. Every novel lives in git-ignored `novels/<your_novel>/` and personal preferences live in git-ignored `user_config/`. Optional cloud tools stay blocked unless you sign an explicit per-novel consent file.
- **Can I customize rules without breaking future updates?**
  Yes. Put personal rules and guidance preferences in `user_config/` — updating UNTW later will not overwrite your novels or personal settings.
- **How mature are the built-in language & genre presets?**
  All `4 × 16 × 7` packs pass automated schema, regex-safety, 8-script, consumer-path, and empirical language-probe checks (`Stage A`), while native human editorial tuning evolves continuously with real-world usage and community feedback. You can customize presets anytime in `user_config/presets/` or opt into future updates via `preset-refresh`.
- **Does the `AGPL-3.0-only` software license apply to my translated novel?**
  No — see [License & Output Ownership](#-license--output-ownership) below.

---

<details>
<summary><strong>🛠️ For Developers & Power Users (CLI Reference, Schemas & Verification)</strong></summary>

- **Full CLI Reference:** [core/workflow/helpers/CLI_INTERFACE.md](core/workflow/helpers/CLI_INTERFACE.md)
- **Schema & Consumer Matrix:** [core/workflow/schemas/SCHEMA_CONSUMER_MATRIX.md](core/workflow/schemas/SCHEMA_CONSUMER_MATRIX.md)
- **Agent Contract & Safety Rules:** [AGENTS.md](AGENTS.md) · [CONTRIBUTING.md](CONTRIBUTING.md) · [CHANGELOG.md](CHANGELOG.md)

Run the full zero-dependency verification suite (`Python 3.11–3.15`, `0` warnings):

```bash
python -B tools/lint_harness.py --strict
python -B tools/sync_agent_bridges.py --check
python -B -W error::DeprecationWarning -m unittest discover -s core/workflow/tests -v
```

</details>

---

## 📄 License & Output Ownership

- **Software License:** GNU Affero General Public License v3.0 only (**`AGPL-3.0-only`**) — see [LICENSE](LICENSE), [NOTICE](NOTICE), and [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).
- **Output Ownership:** UNTW claims no copyright or copyleft over user source texts, glossaries, style guides, or translated outputs solely because they were generated or processed with UNTW. All rights and obligations in the underlying source works, third-party materials, and any output containing substantial portions of UNTW program code remain governed by their respective terms.
