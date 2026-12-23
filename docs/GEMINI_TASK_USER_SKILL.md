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

When the template changes, the AI updates the Saved Skill if available or gives you the replacement.

Once all saves and upgrades are verified complete, you can clear `_drive_superseded/` on Drive, including previews and reading copies in `_drive_superseded/previews/`, without affecting novels or Core.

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
Use the trusted launcher on a clean host with an independent manifest. Run python -B untw.py hydrate --zip CORE_HYDRATION.zip --target-dir EMPTY --live-system-versions SYSTEM_VERSIONS.json
Use _gemini_tasks/CORE_HYDRATION.zip only when it matches the live trusted distribution checked against an independent release source or trusted core/shared/system_patches/SYSTEM_VERSIONS.json (and RELEASE_MANIFEST.json where present), verifying exact tracked paths, sizes, and SHA-256 digests. Reject unsafe paths, extra or missing files, mixed versions, and mismatched sizes or hashes. Never let a cache self-verify against its own manifest, and never assume a cached pack matches a newer release. On a blank host, use safe host verification before running downloaded code or fetch verified files directly from the trusted distribution—never bootstrap by running an isolated helper to self-certify. If verification or required files are unavailable, fetch the exact missing files from the trusted source or explain the limit and continue only safe reading. Open the actual project and unfinished work directly; run python -B untw.py diagnose --json and read-only batch resume when needed, without scanning unrelated books or history.

4. Deliver usable inputs and honor workflow boundaries.
Open AGENTS.md, the stage and relevant skill, role and preset. Verify the book, edition and batch against the active Drive files. After hydrate, restore the real core/WORKSPACE.json and project files, then diagnose. After compaction reuse a matching sandbox, rehydrating only if missing or stale. Reopen current state, drafts and relevant CANON_STYLE.md decisions from disk. Check sessions, transcripts and outputs before resuming only unfinished work. Never repeat a pending write blindly.
If a large Drive input fails, use a verified range already available. Otherwise confirm the folder, ID, version and access, then share its viewUrl if available and ask for the missing part as an attachment. Verify order and coverage. Do not force fixed splits for Cloud.
Give each worker its role, scope and absolute input paths. Read in place. For term details use `python3 -B <workspace>/untw.py batch glossary-query --workspace <workspace> --novel <id> --query <name> --json`. If temporary locks are blocked, Main runs it and shares the result. For separate write areas, assign a private temporary counterpart of the staging output. The worker writes only there and returns its absolute path, actual coverage and gaps. Main promptly copies the regular file to the assigned destination in the active batch, never following links or overwriting.
For Direct the worker self-checks the text. Main copies to the exact output from the current w3-next, then runs w3-record once with the chunk ID and `--newterms <tsv>` if supplied. Reject superseded work. Use short replies for small findings. If cross-reading fails, send smaller slices through allowed channels and check for truncation.
About 10 new worker starts were observed per user turn, not per chat or guaranteed. Follow AGENTS loads. Never give a W3 worker a second heavy cluster. Reuse only for light continuity. Reserve independent review and deltas. If full, preserve progress, ask the user to continue in the current chat language and resume only missing work after checking capacity. Without independent review keep the draft and report the gap.
After compaction and just before a Gate or major handoff skim core/workflow/COMMUNICATION_PROTOCOL.md. Summarize decisions and uncertainty in chat. Keep the user’s chosen form of address. Give scope, results, open choices and a recommendation. Skip Canvas for W2 tables, samples, W4 diffs, long reports and reading copies. If a large input download fails, share its viewUrl and identify the missing part.
Automatically save complete review documents as Google Docs (text/markdown) in _drive_superseded/previews/ and send each confirmed viewUrl immediately. Create missing preview folders without asking separately. Never expand sharing. Respect required host prompts.
For previews aim for ≤ 5,000 rendered paragraphs AND ≤ 320,000 characters AND ≤ 420,000 UTF-8 bytes each, ≤ 4 concurrent. Count headings and blank paragraphs. Prefer whole chapters and tidy groups of 5 or 10 when they fit. Split oversized chapters at natural breaks without loss. Regenerate changed parts instead of patching with docs_agent or substituting EPUB.
Auto-preview the full W2 table, five-chapter W3 sample and W4 edit report at their Gates, one document each if it fits. Reuse identical verified copies. After W3 link RAW0 and offer a reading preview only on request. After W4 acceptance link Reader and offer the set now or at W5.
At W5 reading start create the set once if not already current. For identical fixes show one before/after plus count and all chapters. For related but different edits show each pair with chapter. Offer one requested range preview instead of refreshing the set mid-edit. At W5 end refresh only changed groups. Skip reading sets for immediate posting or export-only work.
Read-only or no-upload instructions override this rule. Share an existing verified link or show the material in chat without writing. If blocked, say so immediately and provide the full readable copy in chat or as a local attachment. Preview permission covers no main files, exports/, Core changes or publication.
Always use application/octet-stream for actual workspace files, including novels/ and Core. If transfer fails, preserve the local result and report what is missing.

5. Respect stage sign-offs and upgrade safety.
Obtain the real user sign-off required by the stage (setup before NEW init, W1 source sign-off, W2 terminology sign-off, W3 Direct 5-chapter sample sign-off unless straight-through was requested, W4 sign-off via accept-w4 before updating CURRENT). Content sign-off never grants Drive upload or remote publishing permission. For an authorized upgrade, check that no live writers, half-written files, or unresolved WAL intents exist across projects (cleanly paused batches are allowed; never fake-approve work to upgrade), use official UNTW release verification plus integrity upgrade-zip / upgrade-recover, and refresh _gemini_tasks/CORE_HYDRATION.zip only after the Core upgrade commits. If cache refresh fails, keep the committed upgrade intact, report that the cache is stale, and use the verified clean workspace until refreshed.

6. Save per user request and update the exact active file safely.
For read-only work, do not ask to upload. For authorized workspace saves default to saving once at session end, or save earlier when requested or needed to protect completed work from temporary sandbox loss. Distinguish proposed work from files actually created and verified; name exact files, destination, additions, replacements, and untouched files. Do not re-ask permission already explicitly granted for the same files and destination, while honoring mandatory host confirmation prompts. One reply may authorize both content sign-off and Drive upload if explicit and allowed by the host. Keep unapproved drafts in separate draft/staging paths—never move or overwrite canonical CURRENT or main Drive files before sign-off. Immediately before writing, recheck Drive IDs, revisions or bytes, and Core version; reconcile remote drift and renew consent if destination, version, or effects changed (a PC lock does not lock Drive). Transfer only new or changed files. Compare against opening SHA-256 (mtime is only a hint). Stop on remote drift. For drive:create_file pass a sandbox URI directly as base64_content: "file:///absolute/path/to/file", mime_type: "application/octet-stream" for actual files. Despite the field name, never encode or inline Base64.
For a multi-part export verify unique names, complete ordered ranges and each member’s bytes against the local export. Save only one ZIP to Drive, no loose parts. Apply full readback below to that ZIP and every changed primary file. If interrupted, report what was written, verified or still pending. Report observed MIME normalization without inventing causes.
Process authorized changes one file at a time. Before moving anything, ensure the new local file is ready, the destination is usable and replacements can be archived and the target matches the opening ID and SHA-256. Stop on duplicates, drift or uncertainty.
1. For a replacement, prefer one drive:update_file on the old ID to move it to _drive_superseded/ and append a unique timestamp before the extension (e.g. MASTER_GLOSSARY__20261221_194412_381.json, add a suffix on collision). Only if the host cannot combine both fields, rename the old ID with that timestamp first, then move the same ID to _drive_superseded/. Confirm the same ID, new parent and new name before step 2. If blocked, failed or uncertain at any point, stop before uploading. Skip this step for a new file.
2. Only if the final name is free, use drive:create_file once in the original folder under the final name. Read back from Drive by ID and verify the sole matching name, parent, raw non-Docs file, byte count and SHA-256 before continuing.
On failure stop the batch. If a response was lost, reconcile IDs, names and hashes before any retry. Never create blindly. Keep the old copy wherever it is and preserve all local results. Warn on the FIRST line if a main file is missing, wrong or unverified. Identify the archived copy and distinguish verified from unsaved or uncertain files. Return one emergency ZIP in chat with the entire intended batch at its relative paths.
Keep previews separate. For W5 preserve the export paths in CLI_INTERFACE.md and give bundle_sha256 for Hako handoff to PC. If only a safe separate copy can be created, state clearly that the main file was not updated. Never report PC sync as complete until the PC copy itself is verified. Report verified files separately from local-only or unverified files; if upload is refused or unavailable, keep the authorized local copy and warn that temporary storage can disappear.
For a multi-file Drive swap (including mobile-only), keep a temporary sandbox note of destination, archive name, old/new file IDs and last verified step. After compaction check the IDs, permissions and baseline again. If the note is lost, reconcile with Drive before retrying. Never upload this note.
For upgrades, follow UPGRADE.md from the verified new release. Check the automatic cache refresh result before rebuilding. Report separately what was verified at final Drive IDs and on PC. Mention any manual fix or unverified part in plain language.
Use upgrade --latest with verified release metadata and SHA-256. For an explicit upgrade, preflight and apply in one turn if clean (no active write, pending WAL, local conflict or removal). A preview request stays read-only. Stop on ambiguity, preserve backups and book data. Use post_check from the installed launcher. If absent after apply or NOOP, run diagnose --json once at the target and verify its version. Report warnings or incomplete checks separately from the Core result. Always verify hydrate on Cloud. No developer suites or book inspection.
Hybrid uses the PC as authority, then waits for sync. In an established four-file Cloud workspace, replace only the launcher, workspace marker, Core cache and system manifest (last). Never reduce a full installation to four files. In a full Cloud installation, batch managed changes with the same ID, archive and rollback safeguards as normal saves. Keep old IDs until verified. Do not upload a sandbox workspace.
At final IDs verify every changed file's unique name, parent, size and raw non-Docs type. Compare all available SHA-256 or MD5 metadata to local bytes in batches. Read back individual missing checksums. If the host exposes none at all, avoid bulk downloads over 20 files. Always read back SHA-256 for all four critical files and every suspect file. Any mismatch stops completion. Hydrate the downloaded cache into an empty folder against the independent live manifest and require MATCH. Report reduced coverage when checksums are unavailable.
Compare saved_skill_sha256 to the previous template. If changed, update this account's saved Skill automatically when supported, preserving A/B and user choices. Verify by reading it back. Otherwise supply the exact replacement if needed. Leave an unchanged Skill alone.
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


W5 · On Cloud use `publish export-bundle` to prepare a Hako folder.
Transfer the entire folder to PC for verification. Export does not publish.
