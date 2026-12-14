#!/bin/bash
# Atomic verdict-gated publish for benchmark receipts.
# Usage: publish-if-pass.sh <attempt-file> <final-file> <mode: verdict|ok>
# - pass: attempt is atomically moved to final (same-filesystem rename)
# - fail or missing artifact: attempt is preserved as a UNIQUE failed receipt,
#   and no pass file appears at final for this attempt.
# Prior final files are never destroyed here — recipes supersede them before running.
# Hardened: destination-directory rejection, mv failure propagation, final regular-file
# verification. Any move failure exits nonzero with the attempt preserved in place.
set -u
ATTEMPT="$1"; FINAL="$2"; MODE="$3"; PRODUCER_RC="${4:-0}"
pass=1
if [ "$PRODUCER_RC" != "0" ]; then
  echo "producer exited nonzero ($PRODUCER_RC): attempt cannot count as pass" >&2
fi
if [ -f "$ATTEMPT" ]; then
  if [ "$MODE" = "verdict" ]; then
    python3 -c "import json,sys; sys.exit(0 if json.load(open('$ATTEMPT')).get('verdict') == 'pass' else 1)" 2>/dev/null && pass=0
  else
    python3 -c "import json,sys; sys.exit(0 if json.load(open('$ATTEMPT')).get('ok') is True else 1)" 2>/dev/null && pass=0
  fi
fi
if [ "$PRODUCER_RC" != "0" ]; then pass=1; fi
if [ "$pass" -eq 0 ]; then
  if [ -d "$FINAL" ]; then
    echo "PUBLISH ABORTED: destination $FINAL is a directory" >&2
    exit 1
  fi
  mv -f "$ATTEMPT" "$FINAL" || { echo "PUBLISH FAILED: mv to $FINAL failed, attempt preserved at $ATTEMPT" >&2; exit 1; }
  [ -f "$FINAL" ] || { echo "PUBLISH FAILED: $FINAL is not a regular file after move" >&2; exit 1; }
  exit 0
fi
uniq="$(date +%s)-$$"
if [ -f "$ATTEMPT" ]; then
  if mv -f "$ATTEMPT" "$FINAL.failed-$uniq.json"; then
    echo "FAILED attempt preserved at $FINAL.failed-$uniq.json (no pass counted)" >&2
  else
    echo "FAILED attempt could not be moved aside; left in place at $ATTEMPT (no pass counted)" >&2
  fi
else
  echo "FAILED attempt produced no artifact at all (no pass counted)" >&2
fi
exit 1
