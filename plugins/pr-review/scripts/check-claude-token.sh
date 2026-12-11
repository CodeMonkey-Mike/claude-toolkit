#!/usr/bin/env bash
# Test the CLAUDE_CODE_OAUTH_TOKEN secret of one or more repos: does it still sign in to Claude?
#
#   check-claude-token.sh <local repo folder> [<local repo folder> ...]
#
# For each repo it pushes a throwaway branch, ci/token-check, holding one workflow that asks Claude for a single word
# with the secret. It waits for the run of that very commit, prints the result and Claude's answer, then deletes the
# branch on GitHub and locally, and checks that nothing is left. The secret is never printed, and GitHub masks it
# too. The commit uses the repo's own author email (its local git config). The repo's main folder is never touched:
# the branch is made in a temporary worktree.
#
# A good token ends with "-> success" and the answer "OK". A bad one fails with "401 OAuth access token is invalid"
# in the answer lines. In a PR review's log, a bad token only shows as Claude stopping after 1 turn and 2 seconds.
#
# Each repo can take several minutes, so a Claude session runs this in the background. If a run is interrupted, the
# next run clears what it left (only branches whose last commit is this script's own).
set -u

BRANCH=ci/token-check
WORKFLOW_NAME="Token check (temporary)"
COMMIT_MSG="Temporary token check (deleted after one run)"
OLD_COMMIT_MSG="Temporary token check (to be deleted)"   # the 2026-12-11 check, before this script

if [ $# -eq 0 ]; then
  echo "Usage: $(basename "$0") <local repo folder> [<local repo folder> ...]" >&2
  exit 2
fi

gh=$(command -v gh || true)
if [ -z "$gh" ] && [ -x "/c/Program Files/GitHub CLI/gh.exe" ]; then
  gh="/c/Program Files/GitHub CLI/gh.exe"
fi
if [ -z "$gh" ]; then
  echo "gh (the GitHub CLI) is not installed, or not on the PATH." >&2
  exit 1
fi

# The repo being checked; cleanup reads these, so they are not local to check_one.
dir="" repo="" tmp="" wt=""

ours() {  # is this commit message one of this script's own?
  [ "$1" = "$COMMIT_MSG" ] || [ "$1" = "$OLD_COMMIT_MSG" ]
}

clear_leftovers() {
  # What an interrupted earlier run left: a worktree, the local branch, the branch on GitHub. Only ever ours.
  # $1: the default branch.
  local base=$1 msg old
  git -C "$dir" worktree prune >/dev/null 2>&1
  if git -C "$dir" show-ref --verify --quiet "refs/heads/$BRANCH"; then
    msg=$(git -C "$dir" log -1 --format=%s "refs/heads/$BRANCH")
    # Ours: its last commit is this script's, or it adds nothing to the default branch (a run stopped before
    # committing).
    if ! ours "$msg" && ! git -C "$dir" merge-base --is-ancestor "refs/heads/$BRANCH" "origin/$base" 2>/dev/null; then
      echo "== $repo: a local branch $BRANCH exists and isn't this script's (\"$msg\"). Left alone; stopping." >&2
      return 1
    fi
    old=$(git -C "$dir" worktree list --porcelain \
          | awk -v b="branch refs/heads/$BRANCH" '/^worktree /{w=substr($0, 10)} $0 == b {print w}')
    if [ -n "$old" ]; then
      git -C "$dir" worktree remove --force "$old" >/dev/null 2>&1
      git -C "$dir" worktree prune >/dev/null 2>&1
    fi
    git -C "$dir" branch -D "$BRANCH" >/dev/null 2>&1
  fi
  if git -C "$dir" ls-remote --exit-code --heads origin "$BRANCH" >/dev/null 2>&1; then
    git -C "$dir" fetch -q origin "refs/heads/$BRANCH" >/dev/null 2>&1
    msg=$(git -C "$dir" log -1 --format=%s FETCH_HEAD 2>/dev/null)
    if ! ours "$msg"; then
      echo "== $repo: $BRANCH on GitHub isn't this script's (\"$msg\"). Left alone; stopping." >&2
      return 1
    fi
    git -C "$dir" -c http.version=HTTP/1.1 push -q origin --delete "$BRANCH" >/dev/null 2>&1
  fi
  if git -C "$dir" show-ref --verify --quiet "refs/heads/$BRANCH" \
     || git -C "$dir" ls-remote --exit-code --heads origin "$BRANCH" >/dev/null 2>&1; then
    echo "== $repo: couldn't clear what an earlier run left on $BRANCH; stopping." >&2
    return 1
  fi
}

cleanup() {
  # Delete the test branch on GitHub and locally, and its worktree, then check. Says what is left; 1 if anything.
  local left=0
  [ -n "$dir" ] || return 0
  git -C "$dir" -c http.version=HTTP/1.1 push -q origin --delete "$BRANCH" >/dev/null 2>&1
  if [ -n "$wt" ]; then
    git -C "$dir" worktree remove --force "$wt" >/dev/null 2>&1
  fi
  if [ -n "$tmp" ]; then
    rm -rf "$tmp"
  fi
  git -C "$dir" worktree prune >/dev/null 2>&1
  git -C "$dir" branch -D "$BRANCH" >/dev/null 2>&1
  if git -C "$dir" ls-remote --exit-code --heads origin "$BRANCH" >/dev/null 2>&1; then
    echo "   LEFT BEHIND: $BRANCH on GitHub (the next run deletes it, or: git push origin --delete $BRANCH)" >&2
    left=1
  fi
  if git -C "$dir" show-ref --verify --quiet "refs/heads/$BRANCH" \
     || git -C "$dir" worktree list --porcelain | grep -qx "branch refs/heads/$BRANCH"; then
    echo "   LEFT BEHIND: the local branch $BRANCH or its worktree, in $dir (the next run clears it)" >&2
    left=1
  fi
  [ $left -eq 0 ] && echo "== $repo: test branch deleted, on GitHub and locally"
  dir="" repo="" tmp="" wt=""
  return $left
}
trap cleanup EXIT
trap 'exit 130' INT TERM HUP

check_one() {
  local url base sha id status concl i
  dir=$1
  url=$(git -C "$dir" remote get-url origin 2>/dev/null) || {
    echo "== $1: not a git repo with an origin" >&2; dir=""; return 1; }
  repo=$(printf '%s' "$url" | sed -E 's#^(https://github\.com/|git@github\.com:)##; s#\.git$##')
  base=$("$gh" repo view "$repo" --json defaultBranchRef --jq .defaultBranchRef.name 2>/dev/null)
  if [ -z "$base" ]; then
    echo "== $repo: gh can't read the repo" >&2
    dir=""
    return 1
  fi
  clear_leftovers "$base" || { dir=""; return 1; }

  tmp=$(mktemp -d)
  wt="$tmp/token-check"
  if ! git -C "$dir" fetch -q origin "$base" || ! git -C "$dir" worktree add -q -b "$BRANCH" "$wt" "origin/$base"; then
    echo "== $repo: couldn't make the test branch" >&2
    cleanup
    return 1
  fi
  mkdir -p "$wt/.github/workflows"
  cat > "$wt/.github/workflows/token-check.yml" <<EOF
name: $WORKFLOW_NAME

# A throwaway test from claude-toolkit's pr-review plugin (check-claude-token.sh): does this repo's
# CLAUDE_CODE_OAUTH_TOKEN still sign in? It never prints the secret, and its branch is deleted after one run.

on:
  push:
    branches: [$BRANCH]

jobs:
  check:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - name: Install Claude Code
        run: curl -fsSL https://claude.ai/install.sh | bash

      - name: Ask Claude for one word
        env:
          CLAUDE_CODE_OAUTH_TOKEN: \${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}
        run: ~/.local/bin/claude -p "Reply with the single word OK" --model sonnet --max-turns 1
EOF
  if ! git -C "$wt" add .github/workflows/token-check.yml || ! git -C "$wt" commit -q -m "$COMMIT_MSG"; then
    echo "== $repo: the test commit failed (see the commit hook's message above)" >&2
    cleanup
    return 1
  fi
  sha=$(git -C "$wt" rev-parse HEAD)
  if ! git -C "$wt" -c http.version=HTTP/1.1 push -q -u origin "$BRANCH" >/dev/null 2>&1; then
    echo "== $repo: the push failed" >&2
    cleanup
    return 1
  fi

  # Only the run of the commit just pushed counts: GitHub keeps the runs of earlier checks.
  id=""
  for i in $(seq 1 24); do
    id=$("$gh" run list --repo "$repo" --commit "$sha" --json databaseId,workflowName \
         --jq ".[] | select(.workflowName == \"$WORKFLOW_NAME\") | .databaseId" 2>/dev/null | head -n 1)
    [ -n "$id" ] && break
    sleep 5
  done
  if [ -z "$id" ]; then
    echo "== $repo: no run for commit ${sha:0:8} started within 2 minutes" >&2
    cleanup
    return 1
  fi
  for i in $(seq 1 60); do
    status=$("$gh" run view "$id" --repo "$repo" --json status --jq .status 2>/dev/null)
    [ "$status" = completed ] && break
    sleep 10
  done
  concl=$("$gh" run view "$id" --repo "$repo" --json conclusion --jq .conclusion 2>/dev/null)
  echo "== $repo: run $id (commit ${sha:0:8}) -> ${concl:-still running after 10 minutes}"
  "$gh" run view "$id" --repo "$repo" --log 2>/dev/null | grep "Ask Claude" | cut -f3 | cut -c30- \
    | grep -v -E '^\s*$|##\[group\]|##\[endgroup\]|shell:|env:|CLAUDE_CODE_OAUTH_TOKEN' \
    | sed -E 's/sk-ant-[A-Za-z0-9_-]+/<token>/g' | head -n 8

  cleanup || return 1
  [ "$concl" = success ]
}

failed=0
for folder in "$@"; do
  check_one "$folder" || failed=1
done
exit $failed
