---
name: make-it-a-check
description: Turn a correction an agent was given ("don't do X", "always Y") into the cheapest check that fails on it, through the plugin's check-maker agent.
argument-hint: "<the correction, in Mike's words>"
---

# /make-it-a-check

Hand the correction to the plugin's **check-maker** agent and relay its report. Do none of the work yourself: a fresh
agent that hasn't seen this session picks the check, so nothing said here anchors it.

1. Call the Agent tool once, with `subagent_type` `make-it-a-check:check-maker` and this brief as the prompt. Fill in
   the repo, and add nothing else: no context from this session, no guess at the check.

   ```
   The correction, as given: $ARGUMENTS
   The repo: <this session's working folder, as a full path>
   The mistake log's script: ${CLAUDE_SKILL_DIR}/scripts/mistakes.py
   ```

2. When it returns, your whole reply is its report, copied exactly in a code block: every line, from `Correction:` to
   `Branch:`. Don't reword, shorten, sum up or add to it. Don't edit a file, run its checks again, push or merge.

If the correction above is empty, ask for it and stop.
