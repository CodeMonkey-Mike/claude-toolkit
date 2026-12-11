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
# next run clears what it left, and only that: a branch whose last commit is this script's own, or one that adds
# nothing to the default branch and whose worktree holds nothing but this script's workflow file. On GitHub it only
# ever deletes a commit it pushed itself, or an earlier run's commit it has read.
set -u

BRANCH=ci/token-check
WORKFLOW_NAME="Token check (temporary)"
WORKFLOW_FILE=.github/workflows/token-check.yml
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

ours() {  # is this commit message one of this script's own?
  [ "$1" = "$COMMIT_MSG" ] || [ "$1" = "$OLD_COMMIT_MSG" ]
}

remote_branch() {  # $1: repo folder. Prints the test branch's commit on GitHub, or nothing. 1 = couldn't check.
  local out code
  out=$(git -C "$1" ls-remote --exit-code --heads origin "refs/heads/$BRANCH" 2>/dev/null)
  code=$?
  case $code in
    0) printf '%s\n' "${out%%[[:space:]]*}" ;;
    2) ;;
    *) return 1 ;;
  esac
}

script_worktree() {  # $1: repo folder, $2: a worktree. Is it this script's, holding nothing but its workflow file?
  local st
  [ "$(basename "$2")" = token-check ] || return 1
  [ -d "$2" ] || return 0
  st=$(git -C "$2" status --porcelain --untracked-files=all 2>/dev/null) || return 1
  [ -z "$(printf '%s\n' "$st" | grep -v -E "^(\?\?|A |AM) $WORKFLOW_FILE\$" | grep -v '^$')" ]
}

clear_leftovers() {
  # What an interrupted earlier run left: a worktree, the local branch, the branch on GitHub. Only ever ours.
  # $1: repo folder, $2: repo name, $3: default branch.
  local d=$1 r=$2 base=$3 msg old rsha
  git -C "$d" worktree prune >/dev/null 2>&1
  if git -C "$d" show-ref --verify --quiet "refs/heads/$BRANCH"; then
    msg=$(git -C "$d" log -1 --format=%s "refs/heads/$BRANCH")
    old=$(git -C "$d" worktree list --porcelain \
          | awk -v b="branch refs/heads/$BRANCH" '/^worktree /{w=substr($0, 10)} $0 == b {print w}')
    if ! ours "$msg"; then
      # A branch that adds nothing to the default branch is ours only if its worktree is this script's own shape.
      if ! git -C "$d" merge-base --is-ancestor "refs/heads/$BRANCH" "origin/$base" 2>/dev/null \
         || { [ -n "$old" ] && ! script_worktree "$d" "$old"; }; then
        echo "== $r: a local branch $BRANCH exists and isn't this script's (\"$msg\"). Left alone; stopping." >&2
        return 1
      fi
    fi
    if [ -n "$old" ] && ! script_worktree "$d" "$old"; then
      echo "== $r: the worktree of $BRANCH ($old) holds other changes. Left alone; stopping." >&2
      return 1
    fi
    if [ -n "$old" ]; then
      git -C "$d" worktree remove --force "$old" >/dev/null 2>&1
      git -C "$d" worktree prune >/dev/null 2>&1
    fi
    git -C "$d" branch -D "$BRANCH" >/dev/null 2>&1
  fi
  if ! rsha=$(remote_branch "$d"); then
    echo "== $r: couldn't check GitHub for an old $BRANCH; stopping." >&2
    return 1
  fi
  if [ -n "$rsha" ]; then
    if ! git -C "$d" fetch -q origin "refs/heads/$BRANCH" >/dev/null 2>&1 \
       || [ "$(git -C "$d" rev-parse FETCH_HEAD 2>/dev/null)" != "$rsha" ]; then
      echo "== $r: couldn't read $BRANCH on GitHub; stopping." >&2
      return 1
    fi
    msg=$(git -C "$d" log -1 --format=%s "$rsha")
    if ! ours "$msg"; then
      echo "== $r: $BRANCH on GitHub isn't this script's (\"$msg\"). Left alone; stopping." >&2
      return 1
    fi
    git -C "$d" -c http.version=HTTP/1.1 push -q --force-with-lease="refs/heads/$BRANCH:$rsha" origin \
      --delete "$BRANCH" >/dev/null 2>&1
  fi
  if git -C "$d" show-ref --verify --quiet "refs/heads/$BRANCH" || ! rsha=$(remote_branch "$d") || [ -n "$rsha" ]; then
    echo "== $r: couldn't clear what an earlier run left on $BRANCH; stopping." >&2
    return 1
  fi
}

# The run in progress. cleanup reads these; they are set only once this run owns what they name.
dir="" repo="" tmp="" wt="" sha="" made_branch=""

cleanup() {
  # Undo this run: its commit on GitHub, its worktree and its local branch. Then check, and name anything left.
  # Returns 1 if anything is left or GitHub couldn't be checked.
  local left=0 rsha
  [ -n "$dir" ] || return 0
  if [ -n "$sha" ]; then          # only ever the commit this run pushed
    git -C "$dir" -c http.version=HTTP/1.1 push -q --force-with-lease="refs/heads/$BRANCH:$sha" origin \
      --delete "$BRANCH" >/dev/null 2>&1
  fi
  if [ -n "$wt" ]; then
    git -C "$dir" worktree remove --force "$wt" >/dev/null 2>&1
  fi
  if [ -n "$tmp" ]; then
    rm -rf "$tmp"
  fi
  git -C "$dir" worktree prune >/dev/null 2>&1
  if [ -n "$made_branch" ]; then
    git -C "$dir" branch -D "$BRANCH" >/dev/null 2>&1
  fi
  if [ -n "$sha" ]; then
    if ! rsha=$(remote_branch "$dir"); then
      echo "   COULDN'T CHECK GitHub: $BRANCH may still be there (the next run deletes it if it is)." >&2
      left=1
    elif [ "$rsha" = "$sha" ]; then
      echo "   LEFT BEHIND: $BRANCH on GitHub (the next run deletes it)." >&2
      left=1
    elif [ -n "$rsha" ]; then
      echo "   $BRANCH on GitHub now holds a commit that isn't this run's; left alone." >&2
    fi
  fi
  if [ -n "$made_branch" ] && git -C "$dir" show-ref --verify --quiet "refs/heads/$BRANCH"; then
    echo "   LEFT BEHIND: the local branch $BRANCH in $dir (the next run clears it)." >&2
    left=1
  fi
  [ $left -eq 0 ] && echo "== $repo: test branch deleted, on GitHub and locally"
  dir="" repo="" tmp="" wt="" sha="" made_branch=""
  return $left
}
trap cleanup EXIT
trap 'exit 130' INT TERM HUP

check_one() {
  local d=$1 r url base id status concl i
  url=$(git -C "$d" remote get-url origin 2>/dev/null) || { echo "== $d: not a git repo with an origin" >&2; return 1; }
  r=$(printf '%s' "$url" | sed -E 's#^(https://github\.com/|git@github\.com:)##; s#\.git$##')
  base=$("$gh" repo view "$r" --json defaultBranchRef --jq .defaultBranchRef.name 2>/dev/null)
  if [ -z "$base" ]; then
    echo "== $r: gh can't read the repo" >&2
    return 1
  fi
  clear_leftovers "$d" "$r" "$base" || return 1

  dir=$d repo=$r                  # from here on, cleanup undoes only what this run made
  tmp=$(mktemp -d)
  if ! git -C "$dir" fetch -q origin "$base"; then
    echo "== $repo: couldn't fetch $base" >&2
    cleanup
    return 1
  fi
  if ! git -C "$dir" worktree add -q -b "$BRANCH" "$tmp/token-check" "origin/$base"; then
    echo "== $repo: couldn't make the test branch" >&2
    cleanup
    return 1
  fi
  wt="$tmp/token-check" made_branch=1
  mkdir -p "$wt/.github/workflows"
  # The workflow names no script file: a repo whose commit hook checks that every script a file names exists
  # (cryptorich-web's file placement) blocked the first real run over a script name in this comment.
  cat > "$wt/$WORKFLOW_FILE" <<EOF
name: $WORKFLOW_NAME

# A throwaway test from the claude-toolkit repo's pr-review plugin: does this repo's CLAUDE_CODE_OAUTH_TOKEN still
# sign in? It never prints the secret, and its branch is deleted after one run.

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
  if ! git -C "$wt" add "$WORKFLOW_FILE" || ! git -C "$wt" commit -q -m "$COMMIT_MSG"; then
    echo "== $repo: the test commit failed (see the commit hook's message above)" >&2
    cleanup
    return 1
  fi
  if ! git -C "$wt" -c http.version=HTTP/1.1 push -q -u origin "$BRANCH" >/dev/null 2>&1; then
    echo "== $repo: the push failed" >&2
    cleanup
    return 1
  fi
  sha=$(git -C "$wt" rev-parse HEAD)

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
