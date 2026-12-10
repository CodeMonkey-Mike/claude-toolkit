# headless-agent

_Started 2026-12-09. Mike's own. The three copies it replaced were in social-media and linkedin-automation._

## What it is for

Some pipelines hand a step to a Claude Code agent and wait for its result, the way they would run ffmpeg:
`claude -p --agent <name> "<prompt>"`. Starting that agent safely took several rules, each learned from a run that
failed. Until 2026-12-09 three programs carried their own copy of those rules, with a comment asking to keep them
identical:

| Program | Repo | What it spawns |
|---|---|---|
| `video-creation/longform-edited/graph/common.py` | social-media | every agent of the longform, vertical and short lanes |
| `video-creation/livestream-repurpose/graph/batch_graph.py` | social-media | the livestream batch's agents (Lane 2 and Lane 3) |
| `skills/find-jobs/find_jobs.py` | linkedin-automation | the `job-fit-reviewer` agent |

Now all three import `scripts/headless_agent.py`. A fix made here reaches every pipeline at once.

**This plugin has no skill, hook or command.** Nothing loads into a session, so there is nothing to install or switch
on. Code reaches it by path: social-media through `scripts/sibling_repos.py` (`headless_agent_dir()`),
linkedin-automation through `find_jobs.py`. Both look for this repo beside them, or where `CLAUDE_TOOLKIT_DIR` says.

## The rules it holds

| Rule | Why (the run that failed without it) |
|---|---|
| Use the real `claude.exe`, never npm's `claude.CMD` shim when the exe exists | The shim runs under cmd.exe, which cuts a multi-line argument at its first newline: every agent got only line one of its prompt (2026-10-01) |
| When `claude` is not on PATH, try the two install places | An npm self-update with sessions open left only temp-named launchers, and every pipeline died (2026-10-22) |
| Clear `CLAUDECODE` and `CLAUDE_CODE_ENTRYPOINT` in the child's environment | A Claude Code session refuses to start inside another one (2026-09-10) |
| "API Error: 529 Overloaded": wait 60 s and run again, once, on the same model | A builder died 3 minutes in and sat unbuilt for an hour (2026-10-27) |
| The weekly Fable allowance is out: run again, once, with `--model opus` | Both advisors of a livestream batch died in 6 seconds (2026-09-14). The flag beats the agent's own model line, so no agent definition is ever edited |

The two retries run only after a run that exited non-zero, in that order, each at most once.

## How a pipeline uses it

```python
sys.path.insert(0, "<claude-toolkit>/plugins/headless-agent/scripts")
from headless_agent import agent_cmd, claude_cmd, headless_env, needs_one_line, one_line, run_with_fallbacks

def once(model):                        # one run; model None = the agent's own model
    base = claude_cmd()
    text = one_line(prompt) if needs_one_line(base) else prompt
    p = subprocess.run(agent_cmd(base, agent, text, model=model), stdin=subprocess.DEVNULL,
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=headless_env(), cwd=project_root)
    return p.returncode, p.stdout + p.stderr

rc, out = run_with_fallbacks(once, agent=agent, say=lambda m: print(f"[my-pipeline] {m}"))
```

The pipeline keeps what is its own: where the log goes, its heartbeat, where a long prompt goes (social-media's
longform graph puts a long one in a file), and the check of the agent's result on disk.

## Tests

`python -m pytest plugins/headless-agent/tests -q` (28 tests, no real agent): each retry rule fires once and stays
quiet when it should, the program search, the environment, and a fake `claude` that refuses like the exhausted
allowance until it is called with `--model opus`.

social-media's `scripts/check-fable-fallback.py` also runs that fake through the real spawn functions of its two
graphs, and fails any new spawner that does not use this module.
