#!/usr/bin/env bash
# Save a Claude Code token as the CLAUDE_CODE_OAUTH_TOKEN secret of one or more GitHub repos, for the claude[bot]
# review (templates/claude-code-review.yml). One token can serve every repo: it belongs to the Claude account, not
# to a repo.
#
#   set-claude-token.sh <owner/repo> [<owner/repo> ...]
#
# Run it in your own terminal, right after `claude setup-token` has printed a token:
#   1. Copy the token. In Git Bash, selecting it with the mouse copies it.
#   2. Run this script with every repo that should get it.
#   3. Paste with Shift+Insert (Ctrl+V does not paste in Git Bash), then press Enter.
#
# The prompt hides what you paste, so the token never shows on screen, in the shell history or in a chat. A token
# the terminal wrapped onto two lines is joined back together. Nothing is saved until the token's start and length
# check out. Then each repo gets it through `gh secret set`, which reads it from stdin, so it is never a command
# argument either. The script never prints the token. Test the result with check-claude-token.sh.
#
# Why each step: claude-toolkit plugins/pr-review/README.md ("What went wrong the first time").
set -u

PREFIX="sk-ant-oat01-"
LENGTH=108                      # every token made so far (2026-12-10) is this long
SECRET=CLAUDE_CODE_OAUTH_TOKEN

if [ $# -eq 0 ]; then
  echo "Usage: $(basename "$0") <owner/repo> [<owner/repo> ...]" >&2
  exit 2
fi

gh=$(command -v gh || true)
if [ -z "$gh" ] && [ -x "/c/Program Files/GitHub CLI/gh.exe" ]; then
  gh="/c/Program Files/GitHub CLI/gh.exe"
fi
if [ -z "$gh" ]; then
  echo "gh (the GitHub CLI) is not installed, or not on the PATH. Nothing was saved." >&2
  exit 1
fi

# Every repo is checked before the token is asked for, so a typo can't leave the token half saved.
for repo in "$@"; do
  if ! "$gh" repo view "$repo" --json name >/dev/null 2>&1; then
    echo "gh can't reach $repo. Check the name, and that gh is signed in (gh auth status). Nothing was saved." >&2
    exit 1
  fi
done

echo "The token will be saved as $SECRET in:"
for repo in "$@"; do
  echo "  $repo"
done
echo
echo "Paste the token now (Shift+Insert), then press Enter. Nothing shows while you paste; that is on purpose."

token=""
while [ ${#token} -lt $LENGTH ]; do
  IFS= read -rs line
  ended=$?                      # non-zero at the end of the input; the last piece may still be in $line
  line=$(printf '%s' "$line" | tr -d '[:space:]')
  if [ -n "$line" ]; then
    token="$token$line"
  elif [ -n "$token" ]; then
    break                       # an empty line after some text ends the input
  fi                            # (an empty line before any text is a stray Enter: keep reading)
  [ $ended -ne 0 ] && break
done
echo

case "$token" in
  "$PREFIX"*) ;;
  *)
    echo "That isn't a Claude Code token: it should start with $PREFIX. Nothing was saved." >&2
    exit 1
    ;;
esac
if [ ${#token} -ne $LENGTH ]; then
  echo "That is ${#token} characters; a token is $LENGTH. Nothing was saved. Copy the whole token and run this again." >&2
  exit 1
fi
echo "The token looks right: $LENGTH characters, starting with $PREFIX."

failed=0
for repo in "$@"; do
  if printf '%s' "$token" | "$gh" secret set "$SECRET" --repo "$repo" >/dev/null 2>&1; then
    updated=$("$gh" secret list --repo "$repo" 2>/dev/null | awk -v s="$SECRET" '$1 == s {print $2}')
    echo "  saved in $repo (updated ${updated:-just now})"
  else
    echo "  NOT saved in $repo: gh secret set failed. Run this again for that repo." >&2
    failed=1
  fi
done
token=""

if [ $failed -ne 0 ]; then
  exit 1
fi
echo "Done. Next: test it with check-claude-token.sh, then revoke the old token at claude.ai/settings/claude-code."
