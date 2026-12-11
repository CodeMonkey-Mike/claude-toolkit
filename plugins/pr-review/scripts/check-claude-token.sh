#!/usr/bin/env bash
# Test the CLAUDE_CODE_OAUTH_TOKEN secret of one or more repos: does it still sign in to Claude?
#
#   check-claude-token.sh <local repo folder> [<local repo folder> ...]
#
# For each repo it pushes a throwaway branch, ci/token-check, holding one workflow that asks Claude for a single word
# with the secret. It waits for that run, prints the result and Claude's answer, then deletes the branch on GitHub
# and locally. The secret is never printed, and GitHub masks it too. The commit uses the repo's own author email
# (its local git config), and the repo's main folder is never touched: the branch is made in a temporary worktree.
#
# A good token ends with "-> success" and the answer "OK". A bad one fails with "401 OAuth access token is invalid"
# in the answer lines. In a PR review's log, a bad token only shows as Claude stopping after 1 turn and 2 seconds.
set -u

BRANCH=ci/token-check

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

check_one() {
  local dir=$1 url repo base tmp wt id status concl i
  url=$(git -C "$dir" remote get-url origin 2>/dev/null) || { echo "== $dir: not a git repo with an origin" >&2; return 1; }
  repo=$(printf '%s' "$url" | sed -E 's#^(https://github\.com/|git@github\.com:)##; s#\.git$##')
  base=$("$gh" repo view "$repo" --json defaultBranchRef --jq .defaultBranchRef.name 2>/dev/null)
  if [ -z "$base" ]; then
    echo "== $repo: gh can't read the repo" >&2
    return 1
  fi
  if git -C "$dir" ls-remote --exit-code --heads origin "$BRANCH" >/dev/null 2>&1; then
    echo "== $repo: a $BRANCH branch is already on GitHub (an earlier test?). Delete it first." >&2
    return 1
  fi

  tmp=$(mktemp -d)
  wt="$tmp/token-check"
  cleanup() {
    git -C "$dir" -c http.version=HTTP/1.1 push -q origin --delete "$BRANCH" >/dev/null 2>&1
    git -C "$dir" worktree remove --force "$wt" >/dev/null 2>&1
    git -C "$dir" branch -D "$BRANCH" >/dev/null 2>&1
    rm -rf "$tmp"
  }

  git -C "$dir" fetch -q origin "$base" && git -C "$dir" worktree add -q -b "$BRANCH" "$wt" "origin/$base" || {
    echo "== $repo: couldn't make the test branch" >&2; cleanup; return 1; }
  mkdir -p "$wt/.github/workflows"
  cat > "$wt/.github/workflows/token-check.yml" <<'EOF'
name: Token check (temporary)

# A throwaway test from claude-toolkit's pr-review plugin (check-claude-token.sh): does this repo's
# CLAUDE_CODE_OAUTH_TOKEN still sign in? It never prints the secret, and its branch is deleted after one run.

on:
  push:
    branches: [ci/token-check]

jobs:
  check:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - name: Install Claude Code
        run: curl -fsSL https://claude.ai/install.sh | bash

      - name: Ask Claude for one word
        env:
          CLAUDE_CODE_OAUTH_TOKEN: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}
        run: ~/.local/bin/claude -p "Reply with the single word OK" --model sonnet --max-turns 1
EOF
  if ! git -C "$wt" add .github/workflows/token-check.yml \
     || ! git -C "$wt" commit -q -m "Temporary token check (deleted after one run)"; then
    echo "== $repo: the test commit failed (see the commit hook's message above)" >&2
    cleanup
    return 1
  fi
  if ! git -C "$wt" -c http.version=HTTP/1.1 push -q -u origin "$BRANCH" >/dev/null 2>&1; then
    echo "== $repo: the push failed" >&2
    cleanup
    return 1
  fi

  id=""
  for i in $(seq 1 24); do
    id=$("$gh" run list --repo "$repo" --branch "$BRANCH" --limit 1 --json databaseId --jq '.[0].databaseId // empty' 2>/dev/null)
    [ -n "$id" ] && break
    sleep 5
  done
  if [ -z "$id" ]; then
    echo "== $repo: no run started within 2 minutes" >&2
    cleanup
    return 1
  fi
  for i in $(seq 1 60); do
    status=$("$gh" run view "$id" --repo "$repo" --json status --jq .status 2>/dev/null)
    [ "$status" = completed ] && break
    sleep 10
  done
  concl=$("$gh" run view "$id" --repo "$repo" --json conclusion --jq .conclusion 2>/dev/null)
  echo "== $repo: run $id -> ${concl:-still running after 10 minutes}"
  "$gh" run view "$id" --repo "$repo" --log 2>/dev/null | grep "Ask Claude" | cut -f3 | cut -c30- \
    | grep -v -E '^\s*$|##\[group\]|##\[endgroup\]|shell:|env:|CLAUDE_CODE_OAUTH_TOKEN' \
    | sed -E 's/sk-ant-[A-Za-z0-9_-]+/<token>/g' | head -8

  cleanup
  echo "== $repo: test branch deleted (GitHub and local)"
  [ "$concl" = success ]
}

failed=0
for dir in "$@"; do
  check_one "$dir" || failed=1
done
exit $failed
