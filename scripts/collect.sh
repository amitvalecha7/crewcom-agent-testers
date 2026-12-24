#!/usr/bin/env bash
# Run on YOUR machine: downloads every encrypted artifact of a run and decrypts it.
# Usage: bash scripts/collect.sh <run_id> [private_key.pem] [out_dir]
# Default key: the one setup.sh created in ~/.mobile-agent-testers/
set -euo pipefail
export PYTHONUTF8=1   # Python on Windows writes cp1252 otherwise: titles in Arabic or Turkish would stop it
RUN=$1
SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
REPO=$(gh repo view --json nameWithOwner -q .nameWithOwner)
PRIV=${2:-$HOME/.mobile-agent-testers/${REPO//\//_}.pem}; OUT=${3:-runs/$1}
# a clean start: what an earlier try left there makes gh refuse to extract ("file exists")
rm -rf "$OUT/enc"; mkdir -p "$OUT/enc"
# only the testers' results, one folder each (not the app, which is large, nor the build log)
for art in $(gh api "repos/$REPO/actions/runs/$RUN/artifacts" --paginate -q '.artifacts[] | select(.expired | not) | .name | select(startswith("results-"))'); do
  gh run download "$RUN" -n "$art" -D "$OUT/enc/$art"
done
for key in "$OUT"/enc/*/*.key.bin; do
  [ -f "$key" ] || { echo "No results to decrypt in run $RUN (expired after 14 days, or the run is still going)"; exit 1; }
  name=$(basename "$key" .key.bin); dir=$(dirname "$key")
  pass=$(openssl pkeyutl -decrypt -inkey "$PRIV" -pkeyopt rsa_padding_mode:oaep -in "$key")
  mkdir -p "$OUT/$name"
  tgz="$dir/$name.tgz"
  openssl enc -d -aes-256-cbc -pbkdf2 -in "$dir/$name.tgz.enc" -pass "pass:$pass" -out "$tgz"
  # The archive was built by jobs that ran untrusted code (the app's own build and the agent that
  # reads the app): refuse a member that escapes the output directory, and refuse symlinks.
  LIST=$(tar tzf "$tgz") || { rm -f "$tgz"; echo "::error::cannot read $name: not a tar archive"; exit 1; }
  if printf '%s\n' "$LIST" | grep -E '(^|/)\.\.(/|$)|^/' >/dev/null; then
    rm -f "$tgz"; echo "::error::refusing $name: an archive member escapes the output directory"; exit 1
  fi
  LISTV=$(tar tvzf "$tgz")
  if printf '%s\n' "$LISTV" | grep -E '^l' >/dev/null; then
    rm -f "$tgz"; echo "::error::refusing $name: the archive contains a symlink"; exit 1
  fi
  tar xzf "$tgz" -C "$OUT/$name"
  rm -f "$tgz"
  # no agent-output.json: no agent ran (map=robot, the map maker with no model)
  [ -f "$OUT/$name/results/agent-output.json" ] && python3 -c "" 2>/dev/null && python3 "$SCRIPT_DIR/agent_status.py" "$OUT/$name/results/agent-output.json" "$OUT/$name/results/agent-errors.txt" "$name" || true
done
echo "Decrypted into $OUT"
if python3 -c "" 2>/dev/null; then   # Windows without Python: the results are there, only the summary is skipped
  python3 "$SCRIPT_DIR/summarize.py" "$OUT" > "$OUT/SUMMARY.md" && echo "Summary: $OUT/SUMMARY.md"
  # opt-in: a short version to your Slack or Discord webhook, from this machine only
  [ -n "${SUMMARY_WEBHOOK_URL:-}" ] && python3 "$SCRIPT_DIR/notify.py" "$OUT" || true
  # Operator-side OneDev filing: enabled only when a token is supplied (env or root/operator-only file).
  # The token itself is never stored in this repo or printed.
  if [ "${ONEDEV_AUTO_FILE:-1}" != "0" ]; then
    ONEDEV_TOKEN_FILE=${ONEDEV_TOKEN_FILE:-$HOME/.mobile-agent-testers/onedev-token}
    if [ -n "${ONEDEV_TOKEN:-}" ] || [ -s "$ONEDEV_TOKEN_FILE" ]; then
      echo "Filing collected tester findings in OneDev..."
      filing=( "$OUT" --limit "${ONEDEV_FILE_LIMIT:-50}" )
      [ -n "${ONEDEV_SLICE:-}" ] && filing+=( --slice "$ONEDEV_SLICE" )
      [ "${ONEDEV_DRY_RUN:-0}" = "1" ] && filing+=( --dry-run )
      ONEDEV_URL="${ONEDEV_URL:-https://onedev.crewcom.app}" \
      ONEDEV_PROJECT_ID="${ONEDEV_PROJECT_ID:-2}" \
      ONEDEV_TOKEN_FILE="$ONEDEV_TOKEN_FILE" \
      python3 "$SCRIPT_DIR/file_onedev.py" "${filing[@]}" \
        || echo "warning: OneDev filing failed; findings remain in $OUT"
    else
      echo "OneDev auto-file skipped: set ONEDEV_TOKEN or ONEDEV_TOKEN_FILE to enable"
    fi
  fi
fi
echo "How did it go? Tell us what it found, or where it got in the way: https://github.com/pierridotite/mobile-agent-testers/issues/new?template=usage-feedback.yml"
