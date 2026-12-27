# Translate a book with UNTW

[Quick Start in English](docs/QUICK_START_EN.pdf) · [Tiếng Việt](docs/QUICK_START_VI.pdf) · [Gemini Tasks](docs/GEMINI_TASK_USER_SKILL.md)

## Start with a scene

On a computer, use the [UNTW setup message](README.md#set-up-on-a-computer) and open the folder containing `untw.py` in an AI app with file access and Python 3.11–3.15 (standard library only). For Gemini Tasks, send one of the [two setup messages](docs/GEMINI_TASK_USER_SKILL.md). The assistant checks available tools on the first task.

During `NEW`, the assistant runs up to two focused discovery turns (routine clarifications do not count as extra turns), confirms the proposed setup **once before initializing**, creates the project once, verifies it once, and shows the next step. Try a request adapted to your book and language pair:

> **NEW (zh → vi)** Lantern Ferry, Chinese to Vietnamese. I translated through chapter 700. Here is the last scene and a newer edition. Find where the story continues. Keep directed pronouns accurate (`chúng ta` vs `chúng tôi` by listener inclusion, `祂` as `Ngài`, sect seniority `师兄/师姐`), keep `一亿` as `100 triệu`, and separate proper-noun titles from ordinary verb uses before translating the batch.

> **NEW (ja → en)** Japanese Light Novel to English, chapters 11–15. Attached: raw source, glossary, and chapter 10’s ending. Keep dual-meaning ruby/gikun intact (`｜怪物《ともだち》` — kanji “monster” vs reading “friend”), track bare `「...」` speaker chains, preserve sudden `敬語` drops, and flag the moment she shifts from surname-plus-honorific to given name (`呼び捨て`).

> **NEW (ko → zh)** Korean Murim/Hunter novel to Traditional Chinese. Separate spoken `"..."` dialogue from silent `'...'` thoughts, treat `[시스템 알림]` status boxes as UI channels rather than chapter headings, distinguish archaic `하오체` martial speech from modern Hunter chat, and verify Hanja roots (`화산파` → `華山派`, `검기` → `劍氣`) before locking names.

For a new book, include the source file, language pair, genre, and any voice preferences; UNTW seeds from its [3D Preset Library](presets/README.md) (`4` source languages × `16` target languages × `7` genres plus on-demand [Rare Cases](presets/RARE_CASE_INDEX.md)) while keeping your book’s choices isolated. For a book already in UNTW, give its folder and where to resume. To split or convert a file only, ask for just that task and specify what to preserve.

If setup stalls, ask your assistant to check Python `3.11`–`3.15` and run `python -B untw.py diagnose --json` (read-only) in the extracted folder.

## Work through the next chapters

Each stage has a clear completion point and stopping rule so you stay in control without unnecessary gates:

| Stage & command | What must finish | Stopping point & how work continues | Example request |
| --- | --- | --- | --- |
| **Setup · `NEW`** | Up to two discovery turns, one initialization, one setup verification. | **Confirm setup once before initialization.** Follow-up Q&A does not count as an extra discovery turn. Reports results and the next path. | “Adopt this book from chapter 701, compare the newer edition, and show the proposed profile before creating files.” |
| **Source · `W1`** | Identify the edition, inspect and clean source, split/build the chapter map, and verify the real chapter range. | **Clean source, matched range, no deletions, and W1+W2 requested together -> report and continue directly into W2.** W1-only or any dirty/ambiguous/excluded item waits for sign-off. | “Match chapter 701 to the end of 700. Keep author notes, flag suspected ads, and check for skipped or duplicated headings.” |
| **Voice & terms · `W2`** | Read 100% of the range, research and self-check terminology, resolve well-grounded items, and present real choices with a recommended default. | **Wait for W2 sign-off**, then apply decisions and run the Direct readiness check before W3. | “Compare names with my glossary. Keep Captain on duty and May at home. Flag edition differences and ambiguous compounds.” |
| **Translate · `W3` (Direct)** | One translator drafts a **5-chapter sample** from the start of scope (or the full batch if shorter). | **Wait for sample feedback/sign-off** on each batch unless you explicitly ask to translate straight through (`--direct`). Revise the sample, pass updated guidance forward, and translate the rest continuously. | “Draft the first 5 chapters directly and keep the sentences short as the river rises. Wait for my notes before continuing.” |
| **Translate · `W3` (Manual copy)** | User-supplied pre-translated copy validated and locked as immutable `RAW0` (no external lane or delivery folder). | Validates edition, source, order, body, and spacing; keeps originals untouched and never overwrites mismatches. | “I already translated chapters 701–720. Intake this file so we can review it in W4.” |
| **Bilingual review · `W4`** | Open a **fresh session after W3**. Proactively review 100% of `SOURCE` ↔ target (target-reader readability is built into this pass; no separate blind-reader pass), patch the W4 draft, and run **Independent QA Option A** on the real baseline-to-candidate diff plus consequential `KEEP`s. | **Always report and wait for W4 sign-off**, even when zero disputes remain. Sign-off commits the verified draft to `CURRENT`. Feedback raised during W4 is resolved right inside W4. | “Check who returns the lantern to whom, keep good lines intact, and run independent QA on all actual changes and risky keeps.” |
| **Revise & export · `W5`** | Apply targeted edits on live current text and/or export or prepare publishing. Use a dedicated session for full multi-turn work. | Execute only the requested scope, even months after a batch closed. Never expand chapter scope or remote permissions automatically. | “I edited the ending in this copy. Fix the same address slip across chapters 701–710 and export only 701 and 703. Keep 702 on hold.” |
| **Learn · `W6`** | Use the W5 chat or the current chat if skipping W5. | Always review before closing. Updates only authorized project files and reports verified effect plus limits. | “Remember the sisters’ on-duty names for this book, keep the flashback exception, and check the next delivery brief.” |

**Purpose determines the stage.** If you message during a W4 review of chapters 601–700 (“Why does chapter 623 use inclusive *we* with an outsider?”), the assistant evaluates that scene, sweeps the same root cause across the active scope, and finishes W4—no session switch, extra turn, or extra gate required. If you return a month later to fix that line and re-export chapters 620–630, the assistant handles it directly in W5 with the same scene-first editing method and your exact requested scope.

**Live edits and older copies stay usable.** In W5, existing manual edits are treated as live input: the assistant checks meaning against `SOURCE`, honors active instructions, settled choices, occurrence exceptions, and before-text checks, and corrects real errors within scope without policing who edited a line. Archived delivered copies (such as referenced posted chapters) and standalone Reader files you hand over are handled directly while preserving the original—without forcing re-import, re-approving W4, or hunting for old pass stamps. An unapproved draft is never promoted to signed-off `CURRENT` on its own.

Open every delivered file and verify chapter headings, first and last lines, notes, and omissions. Exporting a local file never posts to a website.

## Pause, resume, or switch devices

> Pause Lantern Ferry. Tell me what was saved, which chapter was reviewed last, and what still needs my decision.

In the next chat, name the book folder and the next task. `batch resume` is read-only and reports exact state before any write; after an interruption, the assistant reconciles existing sessions, read-only transcripts, and on-disk files (**RESUME FIRST — RE-DISPATCH LAST**) instead of repeating finished slices. If a write was interrupted with a pending WAL intent, keep both copies and compare them before running explicit recovery (`batch recover`).

**Variant A** pairs Antigravity on your computer with Gemini Tasks through Google Drive sync. **Variant B** is for phone-only use with Gemini Tasks and Google Drive. You do **not** need to pre-split source files into 100-chapter / 8 MB chunks just to use Google Drive; only prepare smaller chapter slices on PC if your phone cannot open a very large file. Temporary sandbox drafts can disappear—authorize an interim save separately if needed. The assistant saves authorized changes at session end and reports the verified files and destination. Approving wording alone does not authorize uploads. Work sequentially on the same book between PC and Cloud. When the template changes, the AI updates the Saved Skill if available or gives you the replacement.

From the Google account that owns the UNTW folder, share the entire folder with the other Google account you use for Gemini Tasks and give it **Editor** access. Sign in to Gemini Tasks with the other account. Ask Gemini to set up its own UNTW Saved Skill for the shared folder using the same variant as the owner’s account. The other account can use NEW and W1–W6 as usual in the shared folder. You can work on different books in parallel. **Never run two sessions on the same book at once.** For example, after translating on your phone, wait for Drive to sync before starting the next batch on your computer.

For a reading copy, ask “Send me a Google Docs reading copy of chapters 11–50.”

**Localize artwork.** Send a cover or image folder and ask “Translate the lettering into French and preserve the original art.” With suitable tools the AI saves separate copies in your chosen location or the novel’s artwork folder and links them for you.

**Illustrate a scene.** Share a passage or name a moment. “An elderly mail carrier smiles as she holds out a letter sealed in red wax. A dragon bends down to take it gently between its teeth. Use ink and watercolor in a 3:2 landscape format.”

**Design a cover.** “Read chapters 1–100 and design a portrait cover. Hint at the main conflict without giving away the ending. Leave room for the title and check it at thumbnail size.”

**Keep a character consistent.** “Keep the face and outfit from image 1. Use the brushwork from image 2. Show her sipping tea by the railing.” For recurring characters, ask for a character sheet with views from several angles.

If the chat has no image tool, ask for a prompt and the order of the reference images to use in another tool. [See examples on page 6](docs/QUICK_START_EN.pdf#page=6).

## Posting copies
### Optional Fast Hako publishing

> “Post chapters 150–169 into volume 2 using this Hako story link. Chapter 155 has two saved images — place them at their anchors and verify.”

Just **send the Hako story page link** (accepts both story pages like `/truyen/...`, `/ai-dich/...`, `/sang-tac/...` and management links like `/action/series/{id}/manage`, inferring the public section from same-ID chapter links on the same page with no extra GET) plus your range and goal. When the target and range are clear, the assistant runs directly through **Fast Hako** (4 commands: `publish map`, `publish push`, `publish edit`, `publish admin` and one ledger `publish/hako_ledger.json`). If you ask for a preview or anything is ambiguous, it stops right there.

**Illustrations & ImgBB.** When an explicit publish request includes images, the assistant reuses direct HTTPS URLs you paste (including `LINK_ANH_IMGBB*.txt` files) or URLs cached in the Hako ledger first. It asks for an ImgBB key (`IMGBB_API_KEY` or `user_config/hako_config.json["imgbb_api_key"]`) only when uploading local uncached images — never for text-only books, direct links, previews, or text-only edits. If missing, it shows a 2-step guide:
> “1. Sign in to [ImgBB](https://imgbb.com). 2. Open the [API page](https://api.imgbb.com) and click **Get API key**. You can paste the key in this private chat so I can save it and continue posting, or upload the images yourself and send the direct links.”
On success it replies only “ImgBB key saved” without echoing the key. Text edits keep existing images locked; explicit image additions/changes use `--allow-image-change`. Manual ImgBB upload and web image editing remain available as fallbacks.

| Goal | What the assistant does |
| --- | --- |
| Retrieve authorized text | Preview the table of contents, select volumes, a range, or individual chapters, resume or update a saved download, and rebuild TXT, Markdown, or EPUB 3 offline. |
| Preserve notes | Place `[[note: explanation]]` after the phrase. Keep notes inline, collect endnotes, or omit notes from the export on request. EPUB 3 supports linked footnotes. |
| Map and publish (`map` / `push`) | Match live chapters with the single Hako ledger; batch 1–20 plain-text chapters (up to 5 MB) or create HTML, image, note, or `***`-leading chapters singly. |
| Edit, manage, and delete (`edit` / `admin`) | Edit exact slices in place on the live Hako baseline (locking images and notes unless explicitly changed), move or reorder chapters, manage volumes, add notes (≤500 chars), and delete by ID (distinguishing pending moderator requests from confirmed removal). |

**Mobile-Only** users export 20-chapter Hako TXT splits (`w5-export`) for manual posting in a browser. **On PC**, authenticated actions require Playwright and a local browser profile outside synced folders (check with `publish admin doctor`, which reports `"imgbb_configured"`). Keep passwords and cookies out of chat and Drive. On timeout or uncertain state, the assistant reconciles via `publish map` rather than blindly retrying POST. Exporting a file leaves publication status unchanged.

<details>
<summary>Operator CLI quick reference (W1–W6, recovery, and Fast Hako)</summary>

All novel commands accept `--novel <id>` (and `--batch <id>` where batch-scoped). Run `python -B untw.py <group> --help` for full options.

- **Diagnostics & recovery:** `python -B untw.py diagnose --json` · `python -B untw.py batch resume --novel N --batch B` · `python -B untw.py batch recover --novel N --intent <filename>`
- **W1 Source:** `python -B untw.py batch probe-source --novel N --source <F> --full` · `python -B untw.py batch start --novel N --range <R>` · `python -B untw.py batch check-source --novel N --batch B --source <F> --build-map`
- **W2:** `batch slice-window --mode w2-source` · `batch glossary-query` · `batch reduce-staging --emit-2b-packs` · `patch term` · `patch relation` · `integrity verify-w2-delivery --novel N --batch B`
- **W3 Direct / Manual:** `batch w3-next --chunk-id <ID> --chapters <spec> [--sample-guidance <F>] [--direct]` · `batch w3-record --chunk-id <ID> --output <F>` · `integrity merge-w3-direct` · `integrity intake-raw0 --raw0 <F> --origin <w3_direct|manual>`
- **W4 Review & sign-off:** `batch begin-w4` · `radar scan --draft` · `batch slice-window --mode w4-semantic|w4-native` · `batch slice-window --mode w4-verify --chapters N --lines 101,120 --draft-sha <sha> --out-dir <DIR>` · `patch apply-reader --draft` · `batch build-review-pkg --out-dir <DIR> [--delta-from <sha>] [--keep <F>] [--debug-json]` *(omit `--chapters` with `--delta-from`)* · `batch accept-w4 --accept <draft_sha256>` · Review W6 before `batch close [--keep-staging]`
- **W5 and W6:** `patch apply-reader` · `export w5-export` (`--publish-range`, `--author-notes keep|strip`; for Hako TXT use `--publish-format custom --custom-template FILE`, `split_mode=every_n_chapters`, `split_chapters=20` and target-language headings). Review W6 even if skipping W5.
- **Optional Fast Hako:** `publish map --novel N --series URL [--apply]` · `publish push --novel N --series URL --chapters 150-169 --book ID --file PATH [--apply]` · `publish edit --novel N --series URL --id ID --before TEXT --after TEXT [--allow-image-change] [--apply]` · `publish admin doctor` · `publish admin delete --novel N --series URL --id ID [--apply]`

</details>

---

## Keep your book settings

You can ask for shorter replies, a different review preference, or scoped conventions for a specific arc anytime. All book data (`novels/<novel_id>/`) and personal preferences (`user_config/`) stay separate from UNTW Core.

> “Upgrade UNTW to the latest release, back up and remove only the superseded workflow files I haven’t edited.”

When upgrading, the AI backs up and retires superseded workflow files and refreshes new-novel templates while leaving your novels untouched. Minor edits and re-exports remain available immediately. After upgrading, you can choose which older novels to organize or clean up retired settings (`--clean-config`) now or wait until you resume translation. See [Upgrading](UPGRADE.md).

## Output Ownership

UNTW claims no copyright or copyleft over user source texts, glossaries, style guides, or translated outputs solely because they were generated or processed with UNTW. All rights and obligations in the underlying source works, third-party materials, and any output containing substantial portions of UNTW program code remain governed by their respective terms.
