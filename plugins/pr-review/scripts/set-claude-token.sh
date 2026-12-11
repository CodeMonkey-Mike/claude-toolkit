#!/usr/bin/env bash
# Save a Claude Code token as the CLAUDE_CODE_OAUTH_TOKEN secret of one or more GitHub repos, for the claude[bot]
# review (templates/claude-code-review.yml). One token can serve every repo: it belongs to the Claude account, not
# to a repo.
#
#   set-claude-token.sh <owner/repo> [<owner/repo> ...]
#
# Run it in your own terminal, right after `claude setup-token` has printed a token:
#   1. Copy the token, and only the token. In Git Bash, selecting it with the mouse copies it.
#   2. Run this script with every repo that should get it, and wait for "Paste the token now".
#   3. Paste with Shift+Insert (Ctrl+V does not paste in Git Bash), then press Enter.
#
# From start to end, nothing you type or paste shows on screen. Anything left unread when it ends is thrown away,
# so no piece of a paste can reach the shell, run as a command and land in the history. A token the terminal
# wrapped onto two lines is joined back together. Nothing is saved until every repo lets you change its secrets
# and the token's start and length check out. Then each repo gets it through `gh secret set`, which reads it from
# stdin, so it is never a command argument either. The script never prints the token.
# Test the result with check-claude-token.sh.
#
# If the terminal stops showing what you type after an interrupted run, type `stty sane` and press Enter.
# Why each step: claude-toolkit plugins/pr-review/README.md ("What went wrong the first time").
set -u

PREFIX="sk-ant-oat01-"
LENGTH=108                      # every token made so far (2026-12-10) is this long
SECRET=CLAUDE_CODE_OAUTH_TOKEN

if [ $# -eq 0 ]; then
  echo "Usage: $(basename "$0") <owner/repo> [<owner/repo> ...]" >&2
  exit 2
fi

drain() {
  # Throw away whatever is still waiting in the input: a paste that came early, ran past the token, or whose last
  # line has no Enter yet. A terminal holds that last line back until Enter, where `read` can't see it, and the
  # shell would get it after this script ends. So on a terminal, switch it to hand over bytes as they come
  # (-icanon) and read raw until nothing more arrives for half a second.
  local _junk
  if [ -n "$saved_tty" ]; then
    stty -icanon min 0 time 5 2>/dev/null
    while :; do
      _junk=$(dd bs=4096 count=1 2>/dev/null; printf .)
      [ "$_junk" = "." ] && break
    done
  else
    while IFS= read -rs -t 0.5 _junk; do :; done
  fi
}
saved_tty=""
if [ -t 0 ]; then
  saved_tty=$(stty -g 2>/dev/null)
  stty -echo 2>/dev/null          # hide input for the whole run, not only while a read waits
fi
on_exit() {
  trap '' INT TERM HUP            # a second Ctrl+C now must not stop the terminal from being restored
  token=""
  drain
  if [ -n "$saved_tty" ]; then
    stty "$saved_tty" 2>/dev/null
    stty echo icanon 2>/dev/null    # on in any case: a launcher may have turned echo off before the state was saved
  fi
}
trap on_exit EXIT
trap 'exit 130' INT TERM HUP

gh=$(command -v gh || true)
if [ -z "$gh" ] && [ -x "/c/Program Files/GitHub CLI/gh.exe" ]; then
  gh="/c/Program Files/GitHub CLI/gh.exe"
fi
if [ -z "$gh" ]; then
  echo "gh (the GitHub CLI) is not installed, or not on the PATH. Nothing was saved." >&2
  exit 1
fi

# Every repo is checked before the token is asked for, so a typo or a missing right can't leave it half saved.
# Saving a secret needs admin rights on the repo; reading it is not enough.
for repo in "$@"; do
  admin=$("$gh" repo view "$repo" --json viewerCanAdminister --jq .viewerCanAdminister 2>/dev/null)
  if [ "$admin" != "true" ]; then
    echo "Can't change secrets in $repo: the name is wrong, gh isn't signed in (gh auth status), or the account isn't" \
         "its admin. Nothing was saved." >&2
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
  line=${line//[[:space:]]/}
  if [ -n "$line" ]; then
    token="$token$line"
    if [ ${#token} -lt $LENGTH ] && [ $ended -eq 0 ]; then
      echo "Got ${#token} of $LENGTH characters so far. Press Enter (don't paste again)." >&2
    fi
  elif [ -n "$token" ]; then
    break                       # an empty line after some text ends the input
  fi                            # (an empty line before any text is a stray Enter: keep reading)
  [ $ended -ne 0 ] && break
done
echo

case "$token" in
  "$PREFIX"*) ;;
  *)
    echo "That isn't a Claude Code token: it should start with $PREFIX. Select only the token (not the line above" \
         "it) and run this again. Nothing was saved." >&2
    exit 1
    ;;
esac
if [ ${#token} -ne $LENGTH ]; then
  echo "That is ${#token} characters; a token is $LENGTH. Copy the whole token, and nothing after it, then run this" \
       "again. Nothing was saved." >&2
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
