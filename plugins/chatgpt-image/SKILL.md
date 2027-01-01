---
name: chatgpt-image
description: Make images with ChatGPT by driving the logged-in chatgpt-profile Chrome (Python + Playwright). Use for any ChatGPT image (post images, video b-roll, one image to a given path) and for the chat pool behind them (the chat registry, reconcile, deleting spent chats). Never open chatgpt.com by hand.
---

# chatgpt-image

## What this is

Python tools that make images with ChatGPT's own image model, by driving a real Chrome window that is logged into
Mike's ChatGPT account. There is ONE such Chrome profile on this machine, and ONE list of the chats the tools opened:

- the profile: `%LOCALAPPDATA%\Google\Chrome\chatgpt-profile`
- the chat registry: `%LOCALAPPDATA%\Google\Chrome\chatgpt-image-chats.json`

Every chat the tools open is renamed, recorded in the registry, reused for up to 25 images, and then deleted. That
"chat pool" is what keeps ChatGPT's sidebar clean.

The scripts are in `${CLAUDE_SKILL_DIR}/scripts/` (on this machine:
`C:\Users\mnede\Documents\Claude\monkeystack\plugins\chatgpt-image\scripts\`). 15 files: 4 generators, the pool
(`chat_pool.py`, `chat_delete.py`), 2 clean-up tools, 5 setup and diagnosis tools, the project-settings reader
(`project_folders.py`) and a lint. They lived in `social-media/repurpose/` until 2026-12-09, and every livestream
batch and every longform video since August 2026 has made its images with them.

## The four generators

| You want | Run |
|---|---|
| 2 or more post images, one browser session | `gen_images.py --list <items.json> --prefix x-tweets\|yt-posts\|ig-single\|ig-carousel` |
| ONE post image | `generate_image.py --image-id <8 hex> --slug <kebab-slug> --prompt "..."` (or `--prompt-file`; `--prefix`, default `x-tweets`) |
| A list of b-roll or project images | `gen_batch.py --list <items.json> --prefix broll --outdir <folder>` (or `--batch <id>`; `--fresh` = one new chat for the list) |
| ONE image to any path | `generate_asset.py --output <path.png> --prompt "..."` |

- **Items file:** `[{"image_id": "ab12cd34", "slug": "my-slug", "prompt": "...", "ref": "<path>" or ["<path>", ...]}]`.
  `gen_batch.py` also takes `{"file": "<path>", "prompt": "..."}` items.
- **Output name:** `<prefix>-<image_id>-<slug>.png`. Post images go to `<images base>/<x|yt|ig>/`.
- **Reference images:** `--reference-image <path>` (repeatable), or the item's `ref`. Refer to each in the prompt as
  "the logo shown in the FIRST (SECOND, ...) attached reference image" and give its exact colour.
- **A file that exists is skipped, never overwritten.** To regenerate, move the old file aside and run again with the
  same id and slug. A list that stopped half way is simply run again.
- **Machine lines** (graphs parse them): `IMG OK|SKIP|FAIL purpose=... id=... slug=...`, `PROGRESS n%`,
  `GEN DONE ok=N skip=N fail=N`. Exit 1 when any image failed.
- **`--fake`:** placeholder images and no browser, for sandboxes and checks. It proves the paths, not the capture.

## Before the first run on a machine

1. Python with `playwright` (`pip install playwright`); the tools launch the installed Chrome (`channel="chrome"`).
2. `python setup_chatgpt.py` opens the profile at chatgpt.com. Sign in, then close the window. The session stays in
   the profile; run it again only if ChatGPT logs the profile out.

## Rules

1. **One browser on the profile at a time.** A second launch while a run holds the profile fails (the generators wait
   up to 30 min for it). A caller that can overlap another image run must hold a lock around it. social-media's is
   the `chatgpt` stage of `video-creation/shorts/_tooling/stage_lock.py`; **a second project that makes images on
   this machine takes that same lock.**
2. **Never open chatgpt.com by hand.** Pipeline code opens the profile with `chat_pool.launch_profile(p)`; a probe or a
   diagnosis uses `chat_pool.probe_session(name)`, which registers, retires and deletes whatever chat the probe made.
   A chat opened any other way is never registered and piles up in the sidebar (68 did, in six weeks of 2026).
   `chatgpt-open-lint.py --root <project folder>` flags every other opener in a project.
3. **Never loop `generate_image.py`** for 2 or more images (one browser launch each). Write a list and run
   `gen_images.py` or `gen_batch.py`.
4. **Never re-send a prompt because the page looks stuck.** ChatGPT often finishes the image server-side while the
   automated page spins. The tools wait about 80 s, then reload the chat and take the finished image. A re-send makes
   a second image.
5. **State the aspect ratio in every prompt.** The model defaults to portrait (1024x1536). Say "1:1 square", "4:5",
   "vertical 9:16 portrait" or "Wide landscape 16:9 horizontal image".
6. **Rate cap:** about 50 images per rolling 3 hours. When ChatGPT answers with its cap message, the generator waits
   until the time it names (up to 3 h in total) and sends the same item again. Nothing is lost by stopping a run and
   running it later. The limit can also be a notice on the PAGE that blocks the send: after any failed image the
   generator reads the page for one and logs `USAGE LIMIT on the page`, then waits the same way. With no notice it logs
   `diag screenshot: <path>` (`%TEMP%\chatgpt-diag\`): open that picture before you retry or change chats.
7. **A reference leaks into the next images of the same chat.** Run the items that carry a reference LAST in their
   chat, and say in every prompt without one that the coin's face is "completely plain: no symbol, no logo, no glyph,
   no lettering or marking of any kind". If a leak ships anyway, retire the chat: `delete_chats.py --retire <purpose>`.
8. **`test_chat_lifecycle.py` creates and deletes REAL chats** on the account. Run it only with Mike's OK. An early
   version deleted 7 production chats.

## How the chat pool works

- **One chat per purpose.** The purpose is the `--prefix` (or `--purpose`). The pool reuses the purpose's active chat
  until it holds 25 images, then opens a fresh one. A chat degrades past about 25 images: it stops rendering, or it
  drags the style of earlier images into new ones.
- **Registered at birth.** Right after the first prompt of a fresh chat is sent, `chat_pool.confirm_and_register`
  reads the chat's real id from ChatGPT's backend API, renames the chat `b-roll: <purpose>` (a purpose with "broll" in
  it) or `social: <purpose>` (every other purpose), checks the rename stuck, and records it. A rename that cannot be
  verified is still recorded (`title_unverified`), so the pool keeps track of the chat.
- **That name is the deletion gate.** `chat_delete.py` deletes a chat only if its LIVE title starts with `b-roll` or
  `social`, and only counts a delete once the API answers 404. A person's own chat can never be swept, even if the
  registry is wrong. A chat the gate refuses goes on the registry's `title_gate_skipped` list, for Mike.
- **Nothing outlives a run.** At the end of every run (crash and Ctrl-C included) a chat born in the run with no image
  is retired, the retired list is deleted, and the run's time window is recorded in the registry (`runs`).
- **Clean-up tools:**
  - `delete_chats.py [--dry-run] [--fix]` deletes the retired chats, the chats of batches that are completed or archived
    in the project's batches file, and `--retire <purpose>` on request; then it reconciles the registry against the
    live account in the same browser. `--approved-file <json>` deletes a list of chats Mike approved by URL (the only
    way to delete a chat the registry never recorded). social-media's `cleanup/cleanup.py` runs it on every clean-up.
  - `reconcile_chats.py [--fix] [--since YYYY-MM-DD]` lists the whole account and reports DEAD, DRIFTED, ORPHAN (titled
    by us, unknown to the registry) and REVIEW (unregistered, created during one of our runs). `--fix` repairs the safe
    ones. REVIEW chats are never deleted without Mike's per-URL approval; their list is written to the project's
    `review_dir`. Its counts are saved in the registry (`last_reconcile`), so `delete_chats.py --dry-run` shows them
    without a browser. A test that calls `run_reconcile(fix=True)` on the live account must pass `fix_ids=` (its own
    chats): with a scratch registry, every production chat looks like an orphan.
- **Read-only diagnosis:** `list_chats_api.py` (every chat on the account), `probe_first_prompts.py --ids <file>` (the
  first prompts of given chats), `diag_chatgpt.py` (one prompt in a probe chat, every image URL logged, a screenshot
  to `%TEMP%\chatgpt-diag\`).

## The project's folders: `.claude/chatgpt-image.json`

The tools do not know any project's folders. A project that uses them names its folders in one small file,
`.claude/chatgpt-image.json`, found from the current folder (or named by the `CHATGPT_IMAGE_SETTINGS` environment
variable). Every key is optional, and a relative path is relative to the project root:

| Key | Used by | social-media's |
|---|---|---|
| `images_base` | `gen_images.py`, `generate_image.py`: post images go to `<images_base>/<x\|yt\|ig>/` | `schedule-tweets/images` |
| `reference_dirs` | every generator: a capture identical to an image in these folders is rejected | `["schedule-tweets/images/reference"]` |
| `batch_render_assets` | `gen_batch.py --batch <id>` (`{batch}` = the id) | `video-creation/shorts/{batch}/render-assets` |
| `shared_assets` | `gen_batch.py`: a relative `file` item resolves here; b-roll is never written under it | `video-creation/assets` |
| `batches_file` | `delete_chats.py`: deletes the chats of completed or archived batches | `batches.json` |
| `review_dir` | `reconcile_chats.py`: its list of chats for Mike to review | `repurpose/output` |

**Run the tools from inside the project** (or set `CHATGPT_IMAGE_SETTINGS`). From any other folder they find no
settings and say so; then only the paths on the command line count: no reference folder is checked, a relative
`file` item resolves from the current folder, and nothing guards the shared assets tree. A project with no file still
makes images that way: it passes `--images-base`, `--outdir` or `--output`.

## Switch it on in a project

In the project's `.claude/settings.json`: `"enabledPlugins": {"chatgpt-image@monkeystack": true}`. It is off
everywhere else. On in: `social-media`.
