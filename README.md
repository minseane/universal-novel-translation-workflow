<div align="center">

# Universal Novel Translation Workflow (UNTW)

**Translate novels with AI into 16 languages, from the first chapter to the finished book.**

[**Download**](https://github.com/minseane/universal-novel-translation-workflow/releases/latest) · [Quick start (PDF)](docs/QUICK_START_EN.pdf) · [Use your phone](docs/GEMINI_TASK_USER_SKILL.md) · [Upgrade](UPGRADE.md)

</div>

## Will the names still match in chapter 300?

You called a place *Moonlit Pass* in chapter 1. By chapter 80 it has become *Moonlight Valley*. A character who always addressed her teacher as *Master* suddenly calls him *sir*.

UNTW keeps each novel’s glossary, relationships, voice and progress in its own folder. When you start a new chat, your assistant can pick up the decisions you made earlier.

## Start with one chapter

**On a computer**, download the ZIP, unzip it and open the folder in an AI app such as Antigravity, Codex or Claude Code. Attach your manuscript and try this message.

> Translate chapter 1 from Japanese into English. Keep the dialogue natural. If it’s unclear who’s speaking, show me the passage before you decide.

**On a phone**, put the ZIP or your existing project folder in Google Drive. Follow the [Gemini Tasks guide](docs/GEMINI_TASK_USER_SKILL.md) for your first message.

**Already halfway through a book?** Include your draft and glossary if you have one. Tell the assistant which chapters are already public.

> I’ve translated 80 chapters and published the first 60. Review chapters 61–80, then translate chapter 81.

## What can I do with UNTW?

| Task | How it helps |
|---|---|
| Prepare the source | Split TXT, Word or EPUB files into chapters and check for gaps, duplicates and broken text. |
| Set the tone | Choose from seven genre profiles or share a sample. Keep names, titles and speech patterns consistent. |
| Translate | Work with AI directly or send your terminology to another translation tool and bring the draft back for review. |
| Review | Compare passages with the original, find omissions and request a second, independent reading. |
| Edit and export | Preserve hand edits. Export selected chapters or the whole book as TXT, Markdown or EPUB. Keep notes inline, move them to chapter ends or hide them. Arabic EPUBs support right-to-left reading. |
| Resume work | Save progress and keep recurring corrections for the next batch. |

![Six steps from the manuscript to the finished book](assets/untw-workflow-hero.svg)

## When a reader spots a mistake

Suppose a reader notices that *Moonlit Pass* has become *Moonlight Valley*. Ask the assistant to check whether the original really refers to the same place.

> Compare both names with the source in chapters 12–20. Show me each passage before changing it. Export only the chapters we fix.

## Publish to Hako

On a computer, back up a book you manage, post up to 20 text chapters at once, create and reorder volumes, move chapters and edit notes. Preview the changes before posting.

> Move chapter 21 to volume 2 and fix the character’s name in chapter 23. Keep the notes and show me a preview.

Hako may send older chapter deletion requests to a moderator. UNTW distinguishes a pending request from a confirmed deletion.

## Common questions

**Do I need to code?** Use ordinary messages like the examples above. If Python is missing, see page 1 of the [quick start](docs/QUICK_START_EN.pdf).

**What if my session ends early?** Reopen the folder and ask, “Check what was saved and continue from the first unfinished passage.”

**Do I have to start over after an update?** [Upgrade in place](UPGRADE.md) to keep your books and settings.

[License](LICENSE) · [Output ownership](NOTICE) · [What’s new](CHANGELOG.md)

<details>
<summary>Other resources</summary>

[Vietnamese guide](docs/QUICK_START_VI.pdf) · [Chinese to Vietnamese](https://github.com/minseane/novel-workflow-unified)

<!-- UNTW claims no copyright or copyleft over user source texts, glossaries, style guides, or translated outputs solely because they were generated or processed with UNTW. All rights and obligations in the underlying source works, third-party materials, and any output containing substantial portions of UNTW program code remain governed by their respective terms. -->

</details>
