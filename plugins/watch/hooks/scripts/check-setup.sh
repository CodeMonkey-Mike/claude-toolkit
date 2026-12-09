#!/usr/bin/env bash
# SessionStart hook for /watch.
#
# Whatever this prints is added to the context of EVERY session, so it prints NOTHING
# unless /watch cannot run at all (ffmpeg or yt-dlp missing).
#
# Changed from upstream (claude-toolkit, 2026-12-09):
#   - No "ready" line and no "add a Whisper API key" hint. A local whisper CLI is the
#     default here (see SKILL.md), so a missing key is not a problem to report.
#   - No file-permission warning on Windows. Git Bash reports 644 for every NTFS file
#     and `chmod 600` does not change it, so the warning could never be cleared there.
set -euo pipefail

CONFIG_FILE="$HOME/.config/watch/.env"

# Warn if the secrets file has loose permissions (not on Windows: see the note above).
case "$(uname -s 2>/dev/null || echo unknown)" in
  MINGW*|MSYS*|CYGWIN*) ;;
  *)
    if [[ -f "$CONFIG_FILE" ]]; then
      perms=$(stat -c '%a' "$CONFIG_FILE" 2>/dev/null || stat -f '%Lp' "$CONFIG_FILE" 2>/dev/null || echo "")
      if [[ -n "$perms" && "$perms" != "600" && "$perms" != "400" ]]; then
        echo "/watch: WARNING: $CONFIG_FILE has permissions $perms (should be 600). Fix: chmod 600 $CONFIG_FILE"
      fi
    fi
    ;;
esac

if ! command -v ffmpeg >/dev/null 2>&1 || ! command -v yt-dlp >/dev/null 2>&1; then
  echo "/watch: needs ffmpeg + yt-dlp. Run \`python3 \$CLAUDE_PLUGIN_ROOT/scripts/setup.py\` once to install them."
fi

exit 0
