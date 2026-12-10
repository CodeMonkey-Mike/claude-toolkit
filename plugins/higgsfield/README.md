# higgsfield

_In the toolkit since 2026-12-09. Moved from social-media, where it was `video-creation/skills/higgsfield-*`._

Three skills for Higgsfield, the AI image, video and voice service:

| Skill | What it does | How it reaches Higgsfield | Came from |
|---|---|---|---|
| `higgsfield-generate` | Images and videos (GPT Image 2, Seedance 2.0, Nano Banana 2/Pro, Soul, Kling, Marketing Studio ads), and the Virality Predictor score of a finished video | The `higgsfield` CLI | Higgsfield's own skill for its CLI (version 0.3.0) |
| `higgsfield-soul-id` | Trains a Soul Character (a face model of one person) for `higgsfield-generate --soul-id` | The `higgsfield` CLI | Higgsfield's own skill (version 0.3.0) |
| `higgsfield-voice` | A voice track from the Audio page (Seed Speech, ElevenLabs v3, the custom clones), with a batch driver and a gate that checks every chunk against the script before a credit is spent | Playwright over CDP, in the logged-in `hfbot-profile` Chrome: the voice feature has no API | Mike's own (social-media, June to November 2026) |

**Credits cost real money.** `higgsfield-generate` starts with Mike's rules (Seedance at 480p only), and the voice
skill never generates without Mike's OK.

## Setup, once per machine

1. The CLI: `npm install -g @higgsfield/cli`, then `higgsfield auth login` (it opens a browser).
   `higgsfield account status` shows the plan and the credits.
2. For `higgsfield-voice`: Python with `playwright`, and the `hfbot-profile` Chrome
   (`%LOCALAPPDATA%\Google\Chrome\hfbot-profile`) logged in to Higgsfield once. Its `SKILL.md`, "Launching", has the
   command that starts it with CDP on port 9333.

## What changed when it moved

- The voice scripts save their screenshots in `%TEMP%\higgsfield-voice\shots\` (`HF_SHOTS_DIR` names another
  folder). In social-media they went to its `video-creation/cache/`, through a helper that only exists there.
- The voice scripts run from any folder: `python "<this plugin>/skills/higgsfield-voice/<script>.py"`.
- Shorter `description:` lines for the three skills. Every session in a project that switches this plugin on reads
  them. The three came to 1,974 characters and are 671 now (Higgsfield's two alone were 1,663).
- `higgsfield-generate` starts with "Mike's rules": the Seedance 480p rule from social-media's root `CLAUDE.md`, so a
  project without that file still follows it.

`git log -- plugins/higgsfield` shows each change: the first commit holds the three skills as they were in
social-media.
