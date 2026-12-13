<div align="center">

<p align="center">
  <img alt="Universal Novel Translation Workflow. AI translation &amp; editing for long-running novels across languages." src="assets/untw-cover-banner.png" width="100%" />
</p>

# Universal Novel Translation Workflow (`UNTW`)

**Translate 100 to 5,000+ chapter novels with AI — and keep every character name, pronoun, voice, and manual edit intact from Chapter 1 to The End.**

*A free, open-source, local-first novel translation workflow for the AI assistant you already use — no packages to install, no extra subscriptions, no tool lock-in.*

[![CI](https://img.shields.io/github/actions/workflow/status/minseane/universal-novel-translation-workflow/ci.yml?style=flat-square&label=CI)](https://github.com/minseane/universal-novel-translation-workflow/actions/workflows/ci.yml)
![Python 3.11–3.15](https://img.shields.io/badge/Python-3.11%E2%80%933.15%20stdlib-3776AB?style=flat-square&logo=python&logoColor=white)
![Zero Dependencies](https://img.shields.io/badge/Dependencies-Zero-2EA44F?style=flat-square)
![OS: Windows · macOS · Linux](https://img.shields.io/badge/OS-Windows%20%7C%20macOS%20%7C%20Linux-555555?style=flat-square)
![License: AGPL-3.0-only](https://img.shields.io/badge/License-AGPL--3.0--only-blue?style=flat-square)

[Why Translators Use UNTW](#-why-translators-use-untw) · [Quick Start](#-quick-start) · [What Makes UNTW Different](#-what-makes-untw-different) · [Two Ways to Translate](#-two-ways-to-translate) · [Chat Commands](#-everyday-chat-commands) · [Genres and languages](#-language-and-genre-presets) · [FAQ](#-faq) · [The 6-Stage Workflow](#-the-6-stage-translation-workflow) · [Quick Start PDF (EN)](docs/QUICK_START_EN.pdf) · [PDF (VI)](docs/QUICK_START_VI.pdf) · [Operator Guide](START_HERE.md)

> 📘 **Quick Start Guide (PDF):** [English (`docs/QUICK_START_EN.pdf`)](docs/QUICK_START_EN.pdf) · [Tiếng Việt (`docs/QUICK_START_VI.pdf`)](docs/QUICK_START_VI.pdf) — read directly on GitHub or download and drop into your AI editor chat.

</div>

---

## 💡 Why Translators Use UNTW

Translating 5 chapters with AI is easy. Translating a 500-chapter webnovel or light novel is where everything starts breaking down:

- **Names and skills drift silently:** Chapter 12 calls a blade *Azure Edge*; Chapter 87 calls it *Blue Sword*.
- **Pronouns and voice fall apart:** Rivals suddenly talk like old friends — or genderless Chinese, Japanese, or Korean dialogue flips a character between *he* and *she* mid-scene.
- **Messy raw files corrupt chapters:** Scraped `.epub` books, `.docx` files, or legacy text encodings drop paragraphs, scramble stat tables, or garble punctuation.
- **AI proofreading erases your hard work:** You spend an hour perfecting a key scene by hand, and the next AI pass quietly rewrites it — or alters chapters you already published.
- **Rate limits waste time and money:** A quota pause or editor crash leaves you guessing which chapters finished and paying to re-translate completed work.

**UNTW** turns your existing AI editor (**Antigravity, Claude Code, Codex CLI, Cursor, OpenCode, or VS Code with GitHub Copilot**) into a dedicated long-novel translation studio. Just chat naturally in your own language — UNTW keeps your glossary, character voices, manual edits, and e-book exports organized and protected automatically.

---

## ⚡ Quick Start

> 📘 **Quick Start Guide (PDF):** [English (`docs/QUICK_START_EN.pdf`)](docs/QUICK_START_EN.pdf) · [Tiếng Việt (`docs/QUICK_START_VI.pdf`)](docs/QUICK_START_VI.pdf) — read directly or drop into your AI editor chat anytime.

### Set up on a computer

**1. Ask your assistant to download UNTW and check Python**

Open Antigravity, Codex or another AI app and send this message.

> Check for Python 3.11–3.15 and install it if needed. Download UNTW from <https://github.com/minseane/universal-novel-translation-workflow>, unzip it and show me how to open its folder.

<details>
<summary>Prefer to download it yourself?</summary>

[Download the release ZIP](https://github.com/minseane/universal-novel-translation-workflow/releases/latest), unzip it, then use **Open Folder** in your AI app. You need Python 3.11–3.15.

```bash
git clone https://github.com/minseane/universal-novel-translation-workflow.git
cd universal-novel-translation-workflow
python -B untw.py --help
```

</details>

### 2. Start or adopt a book with `/new`

**Use `/new` the first time you bring a book into UNTW.** The assistant sets up the project folder, source, languages, style and translation method. For a book in progress, include any existing draft, glossary, rules or Skill. Identify the last chapter you published.

- **Provide the essentials.** Give the book title, genre, source language, target language and original file.
- **Share preferences if you have them.** Name your AI agent and any external translation app. Say how well you read the original and what voice you want in the translation.

> /new [Book title], fantasy light novel, Japanese to English. I’m attaching the original and any draft, glossary, rules or Skill from my previous project. I use Antigravity and translate directly here. I read some Japanese. Keep a light, conversational tone.

Review and confirm the settings the assistant proposes. If you plan to use an external app for a new book, name it during `/new` so the workflow can prepare the right files. For an existing project, resume with a stage, book title and chapter range.

### Gemini Tasks and Google Drive

**For people using a Google account.**

### A. Use Antigravity on a computer and Gemini Tasks

1. Install and open [Google Drive for desktop](https://www.google.com/drive/download/). Sign in with the Google account you will use in Gemini Tasks.
2. In **Home**, click **Add more folders to sync** and select the extracted project folder. Wait for it to sync.
3. Open Gemini Tasks on your computer, or on your phone if needed, with the same account. Send this message once to set up the Skill. Use your actual folder name if it differs from **UNTW**.

> Use the UNTW folder in Drive. Read Variant A in docs/GEMINI_TASK_USER_SKILL.md and create my Gemini Tasks Skill so I can continue this translation project.

### B. Use a phone only (no computer)

1. On your phone, [download the file ending in `-source.zip`](https://github.com/minseane/universal-novel-translation-workflow/releases/latest) or choose **Code**, then **Download ZIP** on GitHub.
2. In Google Drive, tap **+** to create a folder. Open that folder, choose **Upload** and select the ZIP.
3. Open Gemini Tasks on your phone with the same Google account. Send the message below using the folder’s name. Gemini unpacks the release in that Drive folder and reads the Skill instructions.

> I only use a phone. Open the UNTW folder in Drive, unpack the ZIP there, then read Variant B in docs/GEMINI_TASK_USER_SKILL.md and create my Gemini Tasks Skill.

**Using several Google accounts to translate?**

1. From the owner’s Drive account, choose **Share** on the **main project folder**. For setup A, use the folder already synced with your computer.
2. Add each Gmail address or Google account you want to use, choose **Editor** access and send the invitation.
3. Sign in to Gemini Tasks with **each Google account you want to translate with**. Set up each Skill once using **A for computer use** or **B for phone-only use**. Name the **shared folder (UNTW)** so each assistant works from the same files and progress.

**Every new Gemini Tasks chat, for both A and B.** Name the **UNTW Skill** and give the stage, book title and chapter range so Gemini runs the translation workflow. For example

> UNTW, run W1 for [book title], chapters 11–20.

The assistant reads the source and saved progress for that stage. In Gemini Tasks, UNTW uses a fast core startup bundle, supports splitting oversized source files into compact parts for smooth cloud work, and always summarizes key outputs for your approval before syncing final deliverables back to Drive. In Antigravity, open the project folder and give the stage, book and chapter range.

### Antigravity Remote Control

Enable **Remote Control** in Antigravity **Settings** on the computer. On your phone, open [Antigravity](https://antigravity.google.com), sign in with the same account and select **Remote**. Keep the computer on and online. To prevent sleep from interrupting the remote session, open **Windows Settings**, select **System**, then **Power & battery**, and set **Sleep** to **Never** for the power mode in use. [Windows sleep settings](https://support.microsoft.com/en-us/windows/experience/power-battery/power-settings-in-windows-11).

<!-- Mobile-Only / Gemini Tasks -->

---


## ✨ What Makes UNTW Different

- **Names, Genders & Relationships Stay Locked Across Thousands of Chapters:** Maintains one master glossary per novel, builds an automatic **Character Gender Guide** for every batch, and remembers how each pair of characters addresses one another — even when their relationship shifts at a specific chapter.
- **Pick Up a Book You Already Started Translating:** Already 150 chapters into a translation with your own glossary? Bring your source, existing translation, and glossary/style files into UNTW — separating unpublished drafts from already-published chapters automatically — and continue cleanly without starting over.
- **Your Manual Edits & Published Chapters Are Sacred — Yet Safely Patchable:** Polish any line yourself and save it with `/save-edits` so AI reviewers never overwrite your phrasing. Once chapters are marked published, UNTW locks them against accidental edits — and when readers report a typo in published chapters, UNTW automatically backs up the original snapshot, patches only the requested chapters, and exports publish-only updates cleanly.
- **Full Transparency & Plain-Language Replies — You Always Have the Final Say:** The assistant always communicates clearly without unnecessary technical jargon and adapts naturally to your questions. Review every suggested edit side by side in full and approve or reject anything in one reply.
- **Language and genre presets:** Translate from Chinese, Japanese, Korean or English with settings for 16 target languages and 7 genres.
- **Resume Exactly Where You Stopped:** Hit a rate limit or close your editor mid-batch? UNTW picks up from the exact unfinished chapter so you never pay to re-translate completed work.
- **100% Local & Private by Default:** Your manuscripts, glossaries, and settings stay strictly on your own computer — never pushed to GitHub or uploaded to any cloud service unless you explicitly choose to.
- **Fix only what readers flagged:** Compare the original passage and the proposed edit, find similar mistakes elsewhere and choose which changes to keep. Try *“Keep “senpai” in dialogue in chapters 12 and 15, keep my hand edits and export just those two chapters.”*
- **Put notes where readers need them:** Explain a pun or cultural reference next to the phrase. Keep notes inline, collect them at the end of each chapter or hide them when exporting. EPUB readers can follow linked notes.
- **Publish to Hako from your computer:** Back up a book you manage. Preview one chapter or post 1–20 new plain-text chapters at a time, up to 5 MB. Compare the draft with the live post and update only the passages you select.
- **Manage chapters:** Edit the title, text or completion status, move chapters between volumes, reorder or delete them. Select several chapters within one volume for deletion. Hako handles each separately and may refer older ones to a moderator.
- **Manage volumes and notes:** Create, rename or reorder volumes, or delete an empty volume. Add, edit, move or remove notes. Prepare publication files in Gemini Tasks and upload them to your reading platform yourself, or switch to a computer and ask your AI agent to post to Hako.

---

## 🔄 The 6-Stage Translation Workflow

> **One-Time Book Setup (`/new` & `/clean-source`):** Start a new book — or adopt an in-progress translation — from `.txt`, `.md`, `.epub`, or `.docx`. Pick your languages and genre once, and safely strip scraped webnovel clutter before your first batch.

After setup, every batch of chapters flows cleanly through **6 focused stages** — just chat naturally with your AI assistant:

| Stage | Command | What It Does For Your Book |
| :--- | :--- | :--- |
| **1. Prepare Your Batch** | `/w1` | Select the next chapter range (e.g., Chapters 1–50), verify that every chapter and line is intact, and prepare a clean, isolated batch workspace. |
| **2. Lock Names & Voice** | `/w2` | Scan upcoming chapters for new characters, places, factions, skills, and dialogue pairs. You approve only what is new or ambiguous — locking names, genders, and tone before translation starts. |
| **3. Translate Your Way** | `/w3` | Translate huge arcs (`500–5,000+` chapters) in your favorite bulk translator app, **or** let your AI assistant translate chapter by chapter directly inside your editor with smooth scene continuity. |
| **4. Independent Proofread & Polish** | `/w4` | A fresh, independent AI reviewer checks your draft against the original text for skipped lines, name drift, pronoun errors, and awkward flow — without touching your manual edits. Every proposed change is shown in full for your approval. |
| **5. Lock & Publish Ready-to-Read Books** | `/w5` | Export clean **EPUB 3** e-books (including right-to-left scripts like Arabic), **Markdown**, **TXT**, or custom chapter splits, and lock published chapters so later passes can never modify them. |
| **6. Learn & Improve for Future Batches** | `/w6` | Capture recurring edits and style preferences from this batch into permanent rules so later chapters come out smoother and require less proofreading over time. |

<p align="center">
  <img alt="Universal Novel Translation Workflow Pipeline: Source Cleanup, Glossary and Character Locking, Flexible Translation, Quality Review, and Publishing" src="assets/untw-workflow-hero.svg" width="100%" />
</p>


---

## 🔀 Two Ways to Translate

Switch freely between bulk apps and direct AI translation on any batch — no re-setup required:

- **Option A — Use Your Favorite External Translation App** *(best for `500–5,000+` chapters with API keys)*:
  UNTW prepares clean chapter packs, locked glossaries, Character Gender Guides, and style briefs ready for **TranslateBooksWithLLMs**, **AiNiee**, **LinguaGacha**, **GalTransl**, **CSV/Markdown**, or any custom format you define in a simple JSON file.
- **Option B — Translate Directly Inside Your AI Assistant** *(best for pilots, tricky arcs, or using your editor subscription)*:
  Translates chapter by chapter while keeping previous-scene context alive so pacing and dialogue stay natural, saves progress continuously, and hands off to a fresh reviewer so the AI never grades its own draft blindly.

---

## 💬 Everyday Chat Commands

Talk naturally in your own language — or type any of these shortcuts:

| Command | What It Does |
| :--- | :--- |
| `/new` | Start a new novel (or adopt an existing translation) and pick language + genre presets. |
| `/clean-source` | Preview and clean scraped webnovel clutter safely without losing story text. |
| `/w1` | Pick your next chapter range and confirm every chapter is intact. |
| `/w2` | Discover new characters, terms, and pronoun pairs and lock them before translating. |
| `/w3` | Translate directly inside your AI assistant (or resume right where you paused). |
| `/w4` | Run an independent AI proofread with full before-and-after review control. |
| `/w5` | Lock published chapters and export clean **EPUB 3**, **Markdown**, **TXT**, or custom splits. |
| `/w6` | Turn recurring fixes into permanent style & glossary lessons for future batches. |
| `/save-edits` | Lock manual edits you made in your text editor so AI reviewers never undo them. |
| `/upgrade` | Update UNTW safely without touching your novels or personal settings (see [UPGRADE.md](UPGRADE.md)). |

---

## 🎭 Language and genre presets

Start from Chinese, Japanese, Korean, or English novels and translate into **16 target languages** (*English, Vietnamese, Chinese, Japanese, Korean, Spanish, Indonesian, Portuguese, Russian, Thai, French, German, Arabic (RTL), Turkish, Italian, and Hindi*) across **7 genres** (*Xianxia/Wuxia, LitRPG/Isekai, Romance/Slice of Life, Sci-Fi/Mystery, Historical/Military, Mythology/Horror, and General Fiction*). You can also add your own presets and keep them when upgrading.

---

## ❓ FAQ

- **Do I have to repost a whole volume to fix one chapter on Hako?**
  Name the chapter and the change. For example, *“Update chapter 23, keep the images and notes and show me a preview.”*

- **Which AI model or editor do I need?**
  Any model and any AI editor you already use. UNTW is 100% model-neutral and ships ready-to-use editor files for **Antigravity, Claude Code, Codex CLI, Cursor, OpenCode, and GitHub Copilot**.
- **Will my private manuscripts or drafts ever be uploaded or pushed to GitHub?**
  No. Every novel lives in git-ignored `novels/<your_novel>/` and personal settings live in git-ignored `user_config/`. Optional cloud tools stay off unless you explicitly opt in for a specific novel.
- **Can I customize translation rules without losing them when UNTW updates?**
  Yes. Your novels, custom presets, and personal preferences stay safely separated from core updates — see [UPGRADE.md](UPGRADE.md). UNTW also includes a quiet, zero-network 21-day reminder between batches suggesting `/upgrade` (which you can turn off anytime).
- **How ready are the built-in language and genre presets?**
  All `4 × 16 × 7` built-in language and genre presets pass automated language and quality checks as ready-to-use starting points, and continue improving from real-world reading and community feedback. You can customize any preset for your book or opt into future preset updates anytime.
- **Does the `AGPL-3.0-only` software license apply to my translated novel?**
  No — see [License & Output Ownership](#-license--output-ownership) below.

---

<details>
<summary><strong>🛠️ For Developers & Power Users (CLI Reference, Schemas & Verification)</strong></summary>

- **Full CLI Reference:** [core/workflow/helpers/CLI_INTERFACE.md](core/workflow/helpers/CLI_INTERFACE.md)
- **Optional Local Wheel Install:** `pip install --no-deps .` exposes the `untw` CLI, which requires `UNTW_ROOT` or `--workspace` pointing to a full UNTW workspace (`git clone` or extracted `source.zip`).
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
