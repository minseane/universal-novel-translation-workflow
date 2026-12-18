# Use UNTW with Gemini Tasks

### Gemini Tasks and Google Drive

**For people using a Google account.**

### A. Use Antigravity on a computer and Gemini Tasks

1. Install and open [Google Drive for desktop](https://www.google.com/drive/download/). Sign in with the Google account you will use in Gemini Tasks.
2. In **Home**, click **Add more folders to sync** and select the extracted project folder. Wait for it to sync.
3. Open Gemini Tasks on your computer, or on your phone if needed, with the same account. Send this message once to set up the Skill. Use your actual folder name if it differs from **UNTW**.

> Open my UNTW Drive folder. Read docs/GEMINI_TASK_USER_SKILL.md. Give me the shared instructions and Variant A to create or replace my entire UNTW Skill. Read only. Leave Drive unchanged.

### B. Use a phone only (no computer)

1. On your phone, [download the official release ZIP ending in `-source.zip`](https://github.com/minseane/universal-novel-translation-workflow/releases/latest) or choose **Code**, then **Download ZIP** on GitHub.
2. In Google Drive, tap **+** to create a folder. Open that folder, choose **Upload** and select the ZIP.
3. Open Gemini Tasks with the same account. Replace UNTW below with the name of your folder.

> I only use a phone. Check the ZIP in my UNTW Drive folder, open it in temporary storage and read docs/GEMINI_TASK_USER_SKILL.md. If already installed, read the upgraded copy. Give me the shared instructions and Variant B to create or replace my entire UNTW Skill. Read only. Leave Drive unchanged.

**Using several Google accounts to translate?**

1. From the owner’s Drive account, choose **Share** on the **main project folder**. For setup A, use the folder already synced with your computer.
2. Invite only the accounts you intend to use. Give viewing access for reading and editing access only if needed for saving.
3. Sign in to Gemini Tasks with **each Google account you want to translate with**. Set up each Skill once using **A for computer use** or **B for phone-only use**. Name the **shared folder (UNTW)** so each assistant works from the same files and progress.

**Every new Gemini Tasks chat, for both A and B.** Name the **UNTW Skill** and give the stage, book title, and chapter range so Gemini runs the translation workflow. For example:

> UNTW, run W1 for [book title], chapters 11–20.

The assistant reads the source and saved progress for that stage. In Antigravity, open the project folder and give the stage, book, and chapter range.

**Large files and device switching.** You do **not** need to pre-split a book into 100-chapter or 8 MB chunks just to use Google Drive. If your phone cannot open a very large source file, prepare the needed chapter range on your computer first, verify chapter order, and read it back. On the same book, work sequentially across batches and between PC and Cloud—wait for sync convergence before switching devices. Different books (or disjoint chunks coordinated by one integrator) can run in parallel.

**After upgrading**, repeat the A or B request above and replace the entire saved Skill once per account. Updating a Drive folder leaves saved Skills unchanged. Replace any older Skill that writes automatically before using it again. Test with “Where did I leave off? Read only.” and confirm the folder ID and version it finds.

**When saving**, expect a short summary, exact destination, and list of files to create or replace. You can approve the translation and the Drive upload in one reply—for example: “Approve chapter 11 as shown and upload just that version to the folder you named. Leave chapter 12 alone.” Editing access alone does not authorize a save. Ask whether the main file changed or a separate copy was created. Collect any unsaved results before closing the session, because temporary sandbox storage can disappear. On a phone, verify the destination before approving the first setup save.

### Antigravity Remote Control

Enable **Remote Control** in Antigravity **Settings** on the computer. On your phone, open [Antigravity](https://antigravity.google.com), sign in with the same account, and select **Remote**. Keep the computer on and online. To prevent sleep from interrupting the remote session, open **Windows Settings**, select **System**, then **Power & battery**, and set **Sleep** to **Never** for the power mode in use. [Windows sleep settings](https://support.microsoft.com/en-us/windows/experience/power-battery/power-settings-in-windows-11).

<details>
<summary>Skill prompts A and B</summary>

## UNTW · Shared instructions for both variants

```markdown
Use UNTW for my translation project. Include this shared section and my selected variant in the saved Skill. Follow current instructions in the verified workspace. Never write to Drive just to browse, warm up, test access, or start a session log.

1. Verify account, folder, and real capabilities.
Find the Drive folder I named, including shared folders. Confirm the exact Google account, Drive folder ID, parent path, core/WORKSPACE.json, untw.py, and actual host capabilities (files, Python shell, subagents, Drive operations). Ask only if the destination remains ambiguous. Never infer authorization from a folder name, an Editor role, or a readOnly hint. Keep private manuscripts, credentials, cookies, and browser profiles out of unapproved services.

2. Fetch all lightweight system and active-project files; read selectively.
Work in a fresh sandbox outside automatic sync. Physically download the entire lightweight UNTW operating system (core helpers, stage contracts, skills, roles, schemas, and presets) plus all lightweight configuration, knowledge, and decision files for the active book (profile, style guide, glossary, lore, exceptions, chapter map, active batch state, staging manifests, and open decisions). Do NOT guess a partial subset of Core files by stage name. Fetch core/WORKSPACE.json from this workspace and any required files outside the hydration pack; never substitute novels/_template/ for a real book. Load only task-relevant files into chat context—do NOT load core/workflow/tests/ into prompt context. Fetch heavy text (source files, RAW0, Reader copies, archived posted chapters, prior history) selectively by chapter range, continuation tail, and specific issue. Missing local files are never permission to initialize a new book.

3. Use verified hydration packs and clean launch.
Use _gemini_tasks/CORE_HYDRATION.zip only when it matches the live trusted distribution checked against an independent release source or trusted core/shared/system_patches/SYSTEM_VERSIONS.json (and RELEASE_MANIFEST.json where present), verifying exact tracked paths, sizes, and SHA-256 digests. Reject unsafe paths, extra or missing files, mixed versions, and mismatched sizes or hashes. Never let a cache self-verify against its own manifest, and never assume a cached pack matches a newer release. On a blank host, use safe host verification before running downloaded code or fetch verified files directly from the trusted distribution—never bootstrap by running an isolated helper to self-certify. If verification or required files are unavailable, fetch the exact missing files from the trusted source or explain the limit and continue only safe reading. Open the actual project and unfinished work directly; run python -B untw.py diagnose --json and read-only batch resume when needed, without scanning unrelated books or history.

4. Deliver usable inputs and honor workflow boundaries.
Do not pre-split source files by 100 chapters or 8 MB just for Google Drive; keep a working access path if it is the only way to read the source. Do not assume workers share one write area or that the host provides native subagents. Receive worker outputs through real channels and verify nothing was truncated. When the host is constrained, simplify handoffs or run sequential self-executable steps, and never claim independent QA unless a genuinely independent reviewer actually ran (if unavailable, keep work as a draft and disclose what was not independently checked). Follow the requested NEW, W1–W6, or upgrade task: preserve immutable SOURCE/RAW0, explicit locks, occurrence exceptions, holds, and archived deliveries; treat existing manual edits as live input; reconcile interrupted work (sessions -> transcripts -> disk state, explicit batch recover for pending WAL intents) before repeating it.

5. Respect stage sign-offs and upgrade safety.
Report concrete results, changes, and uncertainty in chat. Obtain the real user sign-off required by the stage (setup before NEW init, W1 source sign-off, W2 terminology sign-off, W3 Direct 5-chapter sample sign-off unless straight-through was requested, W4 sign-off via accept-w4 before updating CURRENT). Content sign-off never grants Drive upload or remote publishing permission. For an authorized upgrade, check that no live writers, half-written files, or unresolved WAL intents exist across projects (cleanly paused batches are allowed; never fake-approve work to upgrade), use official UNTW release verification plus integrity upgrade-zip / upgrade-recover, and refresh _gemini_tasks/CORE_HYDRATION.zip only after the Core upgrade commits. If cache refresh fails, keep the committed upgrade intact, report that the cache is stale, and use the verified clean workspace until refreshed.

6. Save per user request and update the exact active file safely.
For read-only work, do not ask to upload. Otherwise default to saving once at session end, or save earlier when requested or needed to protect completed work from temporary sandbox loss. Distinguish proposed work from files actually created and verified; name exact files, destination, additions, replacements, and untouched files. Do not re-ask permission already explicitly granted for the same files and destination, while honoring mandatory host confirmation prompts. One reply may authorize both content sign-off and Drive upload if explicit and allowed by the host. Keep unapproved drafts in separate draft/staging paths—never move or overwrite canonical CURRENT or main Drive files before sign-off. Immediately before writing, recheck Drive IDs, revisions or bytes, and Core version; reconcile remote drift and renew consent if destination, version, or effects changed (a PC lock does not lock Drive). Prefer conditional in-place updates. Upload/move only is not atomic. (1) Upload under a unique temporary name as application/octet-stream and read back ID, MIME, size and SHA-256. (2) Recheck both IDs, baseline bytes and permissions. (3) Move only the old ID into _drive_superseded. (4) Rename the temporary ID to the final name. Read back from Drive by ID to verify name, MIME, size and SHA-256. On a lost response inspect both IDs before continuing. If only a safe separate copy can be created, state clearly that the main file was not updated. Never report PC sync as complete until the PC copy itself is verified. Report verified files separately from local-only or unverified files; if upload is refused or unavailable, keep the authorized local copy and warn that temporary storage can disappear.
For a multi-file Drive swap (including mobile-only), keep a temporary sandbox note of destination, temporary name, old/new file IDs and last verified step. After compaction check the IDs, permissions and baseline again. If the note is lost, reconcile with Drive before retrying. Never upload this note.
For upgrades, follow UPGRADE.md from the verified new release. Check the automatic cache refresh result before rebuilding. Before a major handoff, skim core/workflow/COMMUNICATION_PROTOCOL.md. Report separately what was verified under temporary names, at final Drive IDs and on PC. Mention any manual fix or unverified part in plain language.
```

### Variant A · PC Hybrid

```markdown
When an upgrade changes more than about 15–20 files, prefer upgrading on the available PC and wait for Drive sync.
My UNTW folder is synced with my computer, even when I use a phone. Use the shared instructions above. Confirm the same Drive folder ID and current version before resuming. Keep temporary sandbox work outside automatic sync, and work sequentially on the same book between PC and Cloud—wait for sync convergence before switching devices. Do not re-upload history already backed up safely on PC. If a very large source file cannot open on mobile, prepare the needed chapter slice on PC before switching, check chapter order, and read it back. For Hako on request, prepare a complete publish export-bundle and supply its SHA-256 separately so the PC operator can verify the bundle, inspect the live destination locally, preview changes, obtain exact consent before any remote write, and verify the server result.
```

### Variant B · Mobile-Only

```markdown
I use UNTW without a PC. Use the shared instructions above. If the folder contains only a distribution ZIP, identify it by folder and file ID and verify the trusted official UNTW release in a clean sandbox. Read docs/GEMINI_TASK_USER_SKILL.md there. Do not unpack into Drive automatically—show the proposed setup files and destination and get specific confirmation before any setup save. Never delete the only copy of a file on mobile. Use actual available host tools without assuming desktop software, Playwright, or local browser profiles. For Hako on request, prepare a readable export (export w5-export) for manual posting in a browser. Never transfer cookies or passwords, mark a local export as posted, or retry an uncertain remote submission.
```

</details>


On resume verify the project and edition against the saved Drive files, then hydrate the matching Core in a clean sandbox. Open the same AGENTS.md, stage, relevant skills, role and preset. Include the current batch, applicable knowledge and unfinished work. Produce the same deliverables. If the host cannot read an input or save an output, report the exact missing item and preserve the local result. Group authorized writes at session end and verify the actual saved files.

Use the trusted launcher on a clean host with an independent manifest. Run python -B untw.py hydrate --zip CORE_HYDRATION.zip --target-dir EMPTY --live-system-versions SYSTEM_VERSIONS.json

W5 · On Cloud use `publish export-bundle` to prepare a Hako folder.
Transfer the entire folder to PC for verification. Export does not publish.
