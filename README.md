<div align="center">

<p align="center">
  <img alt="Universal Novel Translation Workflow. AI translation &amp; editing for long-running novels across languages." src="assets/untw-cover-banner.png" width="100%" />
</p>

# Universal Novel Translation Workflow (`UNTW`)

**Translate 100 to 5,000+ chapter novels with AI — and keep character names, pronouns, voices, and your edits consistent from Chapter 1 to The End.**

*A free, open-source, local-first novel translation workflow for the AI assistant you already use — core tools use standard Python, no tool lock-in.*

[![CI](https://img.shields.io/github/actions/workflow/status/minseane/universal-novel-translation-workflow/ci.yml?style=flat-square&label=CI)](https://github.com/minseane/universal-novel-translation-workflow/actions/workflows/ci.yml)
![Python 3.11–3.15](https://img.shields.io/badge/Python-3.11%E2%80%933.15%20stdlib-3776AB?style=flat-square&logo=python&logoColor=white)
![Zero Dependencies](https://img.shields.io/badge/Dependencies-Zero-2EA44F?style=flat-square)
![OS: Windows · macOS · Linux](https://img.shields.io/badge/OS-Windows%20%7C%20macOS%20%7C%20Linux-555555?style=flat-square)
![License: AGPL-3.0-only](https://img.shields.io/badge/License-AGPL--3.0--only-blue?style=flat-square)

[Why Translators Use UNTW](#-why-translators-use-untw) · [Quick Start](#-quick-start) · [What Makes UNTW Different](#-what-makes-untw-different) · [Model settings](#choosing-a-model-and-managing-long-chats) · [Chat Commands](#-everyday-chat-commands) · [Genres and languages](#-language-and-genre-presets) · [FAQ](#-faq) · [The 6-Stage Workflow](#-the-6-stage-translation-workflow) · [Quick Start PDF (EN)](docs/QUICK_START_EN.pdf) · [PDF (VI)](docs/QUICK_START_VI.pdf) · [Operator Guide](START_HERE.md)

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

**UNTW** turns your existing AI editor (**Antigravity, Claude Code, Codex CLI, Cursor, OpenCode, or VS Code with GitHub Copilot**) into a dedicated long-novel translation studio. Just chat naturally in your own language — UNTW keeps your glossary, character voices, manual edits, and e-book exports organized by book.

---

## ⚡ Quick Start

> 📘 **Quick Start Guide (PDF):** [English (`docs/QUICK_START_EN.pdf`)](docs/QUICK_START_EN.pdf) · [Tiếng Việt (`docs/QUICK_START_VI.pdf`)](docs/QUICK_START_VI.pdf) — read directly or drop into your AI editor chat anytime.

### Set up on a computer

**1. Ask your assistant to download UNTW and check Python**

Open Antigravity, Codex or another AI app and send this message.

> Check for Python 3.11–3.15 and install it if needed. Download and verify the latest UNTW release from https://github.com/minseane/universal-novel-translation-workflow and extract it into a new UNTW folder. Show me how to open the project and get started.

<details>
<summary>Prefer to download it yourself?</summary>

Open [UNTW on GitHub](https://github.com/minseane/universal-novel-translation-workflow), select the latest release under **Releases**, scroll down to **Assets (downloadable files)**, download the file ending in `-source.zip`, unzip it into a short folder such as **UNTW**, then use **Open Folder** in your AI app. You need Python 3.11–3.15.

```bash
git clone https://github.com/minseane/universal-novel-translation-workflow.git
cd universal-novel-translation-workflow
python -B untw.py --help
```

</details>

### 2. Start or adopt a book with `NEW`

**Use `NEW` the first time you bring a book into UNTW.** The assistant sets up the project folder, source, languages and style. For a book in progress, attach any existing draft, glossary, rules or Skill and identify the last chapter you published.

- **Provide the essentials.** Give the book title, genre, source language, target language and original file.
- **Share preferences if you have them.** Name your AI agent, how well you read the original, and what voice you want in the translation.

**Quick start**

> Guide me through NEW using this source file and suggest how to translate the book.

**With specific preferences**

> NEW The Last Archmage, fantasy, Japanese to English. I use Antigravity. I can’t read the source language. Keep the translation accurate and natural.

Review and confirm the settings the assistant proposes before creating the project. For an existing project, resume with a stage, book title and chapter range.

### Gemini Tasks and Google Drive

**Variant A** pairs Antigravity on your computer with Gemini Tasks through Google Drive sync. **Variant B** is for phone-only use with Gemini Tasks and Google Drive.

### A. Antigravity on your computer + Gemini Tasks with Google Drive sync

1. Install and open [Google Drive for desktop](https://www.google.com/drive/download/). Sign in with the Google account you will use in Gemini Tasks.
2. In **Home**, click **Add more folders to sync** and select the extracted project folder. Wait for it to sync.
3. Open Gemini Tasks with that account and send this message. Substitute your folder name if it differs from **UNTW**.

> Read docs/GEMINI_TASK_USER_SKILL.md in my UNTW folder on Drive. Create or update my UNTW Saved Skill for this account using the shared instructions and Variant A. Leave Drive unchanged.

### B. Phone only · Set up directly on Google Drive

Send this message in Gemini Tasks to set up the folder and Saved Skill together.

> Set up the latest UNTW release from https://github.com/minseane/universal-novel-translation-workflow using docs/GEMINI_TASK_USER_SKILL.md in the source ZIP. Find or create my UNTW Drive folder. Create or update my UNTW Saved Skill with the shared section and Variant B. Show me how to start.

See the [Gemini Tasks guide](docs/GEMINI_TASK_USER_SKILL.md). When the template changes, the AI updates the Saved Skill if available or gives you the replacement. Ask “Upgrade UNTW” to apply a clean update in one turn. New releases are checked at most once a week by default.

> “Gemini, update my UNTW Saved Skill from the latest GitHub release. Keep my current variant, A or B.”

**Using several Google accounts to translate?**

1. From the Google account that owns the UNTW folder, share the entire folder with the other Google account you use for Gemini Tasks and give it **Editor** access.
2. Sign in to Gemini Tasks with the other account. Ask Gemini to set up its own UNTW Saved Skill for the shared folder using the same variant as the owner’s account.
3. The other account can use NEW and W1–W6 as usual in the shared folder. You can work on different books in parallel. **Never run two sessions on the same book at once.**

**Every new Gemini Tasks chat, for both A and B.** Simply name the Skill and tell it what you want to do. For example:

> **UNTW, run W1 and W2 for The Last Archmage, chapters 11–50.**

The AI reads your book data and saved progress on Drive to continue. You can switch between computer and phone without setting up the book again. For example, after translating on your phone, wait for Drive to sync before starting the next batch on your computer. In Antigravity on your computer, open the project folder and give the stage, book and chapter range.

### Antigravity Remote Control

Enable **Remote Control** in Antigravity **Settings** on the computer. On your phone, open [Antigravity](https://antigravity.google.com), sign in with the same account and select **Remote**. Keep the computer on and online. To prevent sleep from interrupting the remote session, open **Windows Settings**, select **System**, then **Power & battery**, and set **Sleep** to **Never** for the power mode in use. [Windows sleep settings](https://support.microsoft.com/en-us/windows/experience/power-battery/power-settings-in-windows-11).

<!-- Mobile-Only / Gemini Tasks -->

---

## ✨ What Makes UNTW Different

- **Names, Genders & Relationships Stay Locked Across Thousands of Chapters:** Maintains one master glossary per novel, builds an automatic **Character Gender Guide** for every batch, and remembers how each pair of characters addresses one another — even when their relationship shifts at a specific chapter.
- **Pick Up a Book You Already Started Translating:** Already 150 chapters into a translation with your own glossary? Bring your source, existing translation, and glossary/style files into UNTW — separating unpublished drafts from already-published chapters automatically — and continue cleanly without starting over.
- **Your Manual Edits Are Respected — and Published Chapters Stay Safely Patchable:** If you polish lines yourself and save the file, the assistant works directly from your latest copy (and flags any meaning slip against the source). When readers report a typo in published chapters, UNTW patches only the passages you select and exports just the updated chapters cleanly.
- **Full Transparency & Plain-Language Replies — You Always Have the Final Say:** The assistant always communicates clearly without unnecessary technical jargon and adapts naturally to your questions. Review clear before-and-after examples with reasons and approve or adjust in one reply.
- **Language and genre presets:** Translate from Chinese, Japanese, Korean or English with settings for 16 target languages and 7 genres.
- **Resume Exactly Where You Stopped:** Hit a rate limit or get interrupted mid-batch? Once you can continue, simply ask the AI to resume. It checks saved progress and picks up the unfinished work so you never re-translate completed chapters.
- **Local & Private by Default:** Your manuscripts, glossaries, and settings stay on your own computer and are git-ignored by default. Optional AI hosts or Google Drive follow their own data policies when you choose to use them.
- **Fix only what readers flagged:** Compare the original passage and the proposed edit, find similar mistakes elsewhere and choose which changes to keep. Try *“Keep ‘senpai’ in dialogue in chapters 12 and 15, keep my hand edits and export just those two chapters.”*
- **Put notes where readers need them:** Explain a pun or cultural reference next to the phrase. Keep notes inline, collect them at the end of each chapter or hide them when exporting. EPUB readers can follow linked notes.
- **Localize artwork.** “Translate the cover and banner into French. Match the lettering, colors and layout. Change only the text. Keep faces and brushwork intact.” Save a separate copy and keep the original.
- **Illustrate a scene.** Share a passage or name a moment. “An elderly mail carrier smiles as she holds out a letter sealed in red wax. A dragon bends down to take it gently between its teeth. Use ink and watercolor in a 3:2 landscape format.”
- **Design a cover.** “Read chapters 1–100 and design a portrait cover. Hint at the main conflict without giving away the ending. Leave room for the title and check it at thumbnail size.”
- **Keep a character consistent.** “Use image 1 for the mail carrier’s face, hair and clothes. Match image 2’s ink and watercolor. Draw her in profile reading a letter on the dragon’s back.” For more scenes, request a character sheet.
- **If the chat has no image tool.** Name the tool you plan to use, such as Google Flow, Nano Banana Web or Midjourney. “Write a Google Flow prompt for the mail carrier and the dragon. Include the aspect ratio, which images to upload in what order, what each image is for and which details to keep.” [See examples on page 6](docs/QUICK_START_EN.pdf#page=6).
- **Download chapters from a Hako link.** Send the link, preview the contents and choose the full series, a volume or selected chapters in TXT, Markdown or EPUB. “Download chapters 10–25 as an EPUB and keep the notes.”
- **Optional Fast Hako publishing (Vietnamese-target books):** Just **send the Hako story page link** (accepts both story pages `/truyen/...`, `/ai-dich/...`, `/sang-tac/...` and management links `/action/series/{id}/manage`, inferring the public section from same-ID chapter links on the same page with no extra GET) plus your chapter range. Four commands (`publish map`, `publish push`, `publish edit`, `publish admin`) and one ledger (`publish/hako_ledger.json`) post 1–20 plain-text chapters (up to 5 MB), create HTML/image/note/`***` chapters singly, and patch exact slices on the live post without overwriting untouched prose.
- **Illustrations & ImgBB:** When an explicit publish request includes images, the assistant reuses direct HTTPS links you paste (including `LINK_ANH_IMGBB*.txt` files) or URLs stored in the Hako ledger first. It asks for an ImgBB key (`IMGBB_API_KEY` or `user_config/hako_config.json["imgbb_api_key"]`) only when uploading local uncached images — never for text-only books, direct links, previews, or text-only edits. If missing, it shows:
  > “1. Sign in to [ImgBB](https://imgbb.com). 2. Open the [API page](https://api.imgbb.com) and click **Get API key**. You can paste the key in this private chat so I can save it and continue posting, or upload the images yourself and send the direct links.”
  On success it replies only “ImgBB key saved” without echoing the key. Text edits lock existing images; explicit image changes use `--allow-image-change`. Manual ImgBB upload and web editing remain available as fallbacks.
- **Manage chapters:** Edit the title, text or completion status, move chapters between volumes, reorder or delete them. Select several chapters within one volume for deletion. Hako handles each separately and may refer older ones to a moderator.
- **Manage volumes and notes:** Create, rename or reorder volumes, or delete an empty volume. Add, edit, move or remove notes. Prepare publication files in Gemini Tasks and upload them to your reading platform yourself, or switch to a computer and ask your AI agent to post to Hako.

---

## 🔄 The 6-Stage Translation Workflow

> **One-Time Book Setup (`NEW`):** Start a new book — or adopt an in-progress translation — from `.txt`, `.md`, `.epub`, or `.docx`. Choose the languages, genre and narrative voice. You can also ask the AI to clean ads, watermarks, and web clutter from an entire raw file on its own (saving a clean copy while keeping the original intact) without starting W1 or translating.

You can take the reading copy right after W4. Use W5 for feedback or additional exports. The agent always reviews W6 before closing the batch.

> **Run only one batch at a time for each book.** Finish chapters 101–200 before starting 201–300. Different books can run in parallel.

| Stage | Command | What It Does For Your Book |
| :--- | :--- | :--- |
| **1. Prepare Your Batch** | `W1` | Start a new chat. Clean and split the chapter range and verify every chapter and line is intact. Clean source, matched range, no deletions, and W1+W2 requested together continues straight to W2; W1-only or dirty/ambiguous items wait for sign-off. |
| **2. Lock Names & Voice** | `W2` | Continue in the W1 chat to scan upcoming chapters for new characters, terms, genders, and dialogue pairs. Approve only what is new or ambiguous before translation starts. |
| **3. Translate the story** | `W3` | Start a fresh chat to translate the selected chapters in parallel, following each scene and the agreed terminology. |
| **4. Source Review & Independent QA** | `W4` | Start a new chat to review. The assistant checks the entire batch against the original, fixes related errors, and runs a genuine independent review on all edits and important passages that should stay unchanged before you confirm the reading copy. |
| **5. Revise, Export & Publish** | `W5` | Start a new chat to give feedback. Export to **EPUB 3**, **Markdown**, **TXT** or custom splits. Author notes stay unless you ask to hide them. Hako publishing is available on request. |
| **6. Learn & Improve for Future Batches** | `W6` | Capture recurring edits and style preferences for this book only so later chapters come out smoother. Review W6 in the W5 chat or the current chat if you skip W5. |

> **Get the reading copy after W4 and run W6 before closing**
> “Approve W4. Send the reading copy for chapters 11–50 plus TXT for Hako / EPUB. Check the files. Skip W5 if no further edits or exports are needed. Run W6 and close the batch.”
>
> If you don’t need files, say “Approve W4. No files needed. Skip W5, run W6 and close the batch.”
> If there is nothing new to learn, the agent confirms briefly and closes the batch.

<p align="center">
  <img alt="Universal Novel Translation Workflow Pipeline: Source Cleanup, Terms and Character Voice, Flexible Translation, Source and Independent Review, Revision and Publishing, and Learning" src="assets/untw-workflow-hero.svg" width="100%" />
</p>

---

## Choosing a model and managing long chats

Choose the model and Effort (reasoning level) for the Main Agent. Where supported, it assigns work to Subagents and selects their settings.

- **Mid-tier · Balanced** · Helium, Sonnet. Use High for **W1–W6**, NEW/Upgrade `v2` blind reads, and **by default for W2/W4/W6 Independent QA (1–3 equal peers)**.
- **High-tier · Premium** · Neon, Opus. **Prefer for Main and primary QA at NEW** (and primary QA for older `v2` foundation profile refreshes in Upgrade). In W2/W4/W6, reserve it for exceptionally hard scenes or explicit requests.

For book-specific choices at NEW and older `v2` profile refreshes in Upgrade, a mid-tier reader tries the setup without seeing Main’s conclusions when both tiers and enough calls are available. Main fixes confirmed issues before a fresh reviewer checks the source. With one tier or call, one independent reviewer does both. At W6, changes to Profile, Canon or Domain prompt the same reviewer to check all three in one pass.

| Stage | Model | Effort and task |
|---|---|---|
| NEW | High-tier | High. Prioritize foundation setup, names, relationships, narrative voice and primary QA (Mid-tier High blind read; Mid-tier Main works when saving quota). |
| W1–W2 · Source and terms | Mid-tier | High. Clean the source and agree on names and terms. |
| W3 · Translate | Mid-tier | High. Follow the approved terms and narrative voice. |
| W4 · Review | Mid-tier | High. Check against source and fix errors; Independent QA defaults to 1–3 equal mid-tier High peers. |
| W5 · Revise and export | Mid-tier | High. Apply feedback, export in your chosen format, or run optional Fast Hako. |
| W6 · Lessons learned | Mid-tier | High. Reserve High-tier for complex cross-batch root-cause analysis when needed. |

**XHigh can use more time and quota without improving the translation.**

**When should I switch models?**  
Avoid switching models mid-chat. You may lose the cache and spend more quota rereading the chat. The cache may also expire after a long break. Wait for the reply to finish before changing the model or Effort.

**Midway through a long task · Use /compact**  
If supported, use /compact at 65–75% of the context window. Avoid waiting until 85–90%. Ask the AI to check saved progress, then remind it of decisions you made only in chat.

> “Check the saved draft and continue translating.”

**When should I start a new chat?**  
Start a new chat for W1, W3, W4 and W5. Keep W2 in the W1 chat and W6 in the W5 chat.  
Let the AI save your progress before switching chats. Wait for Drive to sync before resuming on another device.

> “W1 The Last Archmage, chapters 11–50.”

**Rate limit (429) or lost connection**  
Wait for your quota or connection to return, then continue in the same chat. You can keep your progress.

> “Please continue.”

**Four ways to save quota**  
1. Choose the model and Effort for each stage from the table.  
2. For quick questions, lower Effort on the same model to reuse the cache.  
3. Group questions, errors and feedback in one message. Identify each chapter and passage.  
4. Follow the advice above on new chats. A full context can waste quota and make the AI less effective.  

---

## 💬 Everyday Chat Commands

Talk naturally in your own language — or type any of these shortcuts:

| Command | What It Does |
| :--- | :--- |
| `NEW` | Start a new novel (or adopt an existing translation) and choose languages, genre and narrative voice. |
| `W1` | Clean and split your next chapter range and confirm the source report. |
| `W2` | Discover new characters, terms, and pronoun pairs and lock them before translating. |
| `W3` | Translate the selected chapters in parallel. |
| `W4` | Open a fresh chat to review against the original, run independent QA, and approve the reading copy. |
| `W5` | Apply reader feedback, export clean **EPUB 3**, **Markdown**, **TXT**, or custom splits, or publish to Hako. |
| `W6` | Turn recurring fixes into scoped style & glossary lessons for this book when useful. |
| `upgrade` | “Upgrade UNTW to the latest release, back up and remove only the superseded workflow files I haven’t edited.” [UPGRADE.md](UPGRADE.md) |

---

## 🎭 Language and genre presets

When starting a new book, pick **1 primary genre** (and up to **2 secondary flavors**) alongside your language pair so UNTW sets up suitable voice, punctuation, and error-check defaults right away.

### Supported Languages
- **4 Source Languages:** Chinese (`zh`), Japanese (`ja`), Korean (`ko`), English (`en`)
- **16 Target Languages:**

| Region / Group | Target Languages |
|---|---|
| **Global & European** | English (`en`), Spanish (`es`), Portuguese (`pt`), French (`fr`), German (`de`), Italian (`it`), Russian (`ru`), Turkish (`tr`) |
| **Asian & Middle Eastern** | Vietnamese (`vi`), Chinese (`zh`), Japanese (`ja`), Korean (`ko`), Indonesian (`id`), Thai (`th`), Hindi (`hi`), Arabic (`ar`) |

### 7 Built-in Genre Presets

| Preset | Best suited for |
|---|---|
| **Fantasy / Xianxia / Xuanhuan** | Cultivation, martial arts, magic, Eastern and Western fantasy worlds |
| **Light Novel / Isekai / LitRPG** | Portal fantasy, stat screens, game systems, brisk dialogue |
| **Urban / Romance / Slice of Life** | Contemporary romance, school life, workplace, and everyday stories |
| **Historical / Military** | Period drama, warfare, court politics, and historical settings |
| **Sci-Fi / Mystery / Thriller** | Futuristic tech, detective work, suspense, and logical mysteries |
| **Mythology / Horror / Supernatural** | Mythic lore, eldritch horror, ghosts, and supernatural suspense |
| **General Fiction** | General literary or mixed fiction outside a fixed genre template |

See [presets/README.md](presets/README.md) for the full preset library. Presets are ready-to-use starting points; your source text and book-specific choices always take priority, and preset updates never overwrite an existing book.

---

## ❓ FAQ

- **Do I have to repost a whole volume to fix one chapter on Hako?**  
  Send the Hako story page link (or management link) and name the chapter and change. For example, *“In chapter 23, change Ann to Anne. Keep images and notes.”* The assistant patches only the approved slice on the live post.
- **Which AI model or editor do I need?**  
  Any model and any AI editor you already use. UNTW is 100% model-neutral and ships ready-to-use editor files for **Antigravity, Claude Code, Codex CLI, Cursor, OpenCode, and GitHub Copilot**.
- **Will my private manuscripts or drafts ever be uploaded or pushed to GitHub?**  
  No. Every novel lives in git-ignored `novels/<your_novel>/`. Optional AI hosts or Google Drive follow their own data policies when you choose to use them.
- **Can I customize translation rules without losing them when UNTW updates?**  
  Yes. [Upgrading](UPGRADE.md) updates Core and the templates used for new novels while leaving existing books untouched. Afterward, the AI reopens the updated guide and asks once for any older `v1` novels to migrate (backed up and verified) or older `v2` profiles to refresh (two-tier pre-write independent QA, deferring open `W2–W5` batches). Minor edits and re-exports remain available immediately.
- **How ready are the built-in language and genre presets?**  
  The built-in language and genre presets (see [presets/README.md](presets/README.md)) provide ready-to-use starting points that you can tailor to each book as you translate.
- **Does the `AGPL-3.0-only` software license apply to my translated novel?**  
  No — see [License & Output Ownership](#-license--output-ownership) below.

---

<details>
<summary><strong>🛠️ For Developers & Power Users (CLI Reference, Schemas & Verification)</strong></summary>

- **Full CLI Reference:** [core/workflow/helpers/CLI_INTERFACE.md](core/workflow/helpers/CLI_INTERFACE.md)
- **Optional Local Wheel Install:** `pip install --no-deps .` exposes the `untw` CLI, which requires `UNTW_ROOT` or `--workspace` pointing to a full UNTW workspace (`git clone` or extracted `source.zip`).
- **Schema & Consumer Matrix:** [core/workflow/schemas/SCHEMA_CONSUMER_MATRIX.md](core/workflow/schemas/SCHEMA_CONSUMER_MATRIX.md)
- **Agent Contract & Safety Rules:** [AGENTS.md](AGENTS.md) · [CONTRIBUTING.md](CONTRIBUTING.md) · [CHANGELOG.md](CHANGELOG.md)

Run the zero-dependency verification suite (`Python 3.11–3.15`):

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

W5 · For manual web posting or mobile-only work, ask “Export chapters 150–169 as Hako-ready TXT (split 20 chapters per file using a custom TXT template and your target-language headings).” On a computer, send the Hako story page link (or management link) and chapter range to use optional Fast Hako (`publish map`, `publish push`, `publish edit`, `publish admin`).
