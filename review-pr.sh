#!/bin/bash
# Lets your local DevPilot review a pull request, shows you the review, and posts it only if you say yes.
# Usage: bash review-pr.sh https://github.com/owner/repo/pull/1
set -euo pipefail
API=${API:-http://127.0.0.1:8000}
[ $# -eq 1 ] || { echo "Usage: bash review-pr.sh <link to the pull request>"; exit 1; }
curl -s "$API/health" >/dev/null || { echo "DevPilot isn't running at $API"; exit 1; }

send() { curl -sS -X POST "$API$1" -H "Content-Type: application/json" -d "$2"; }
field() { python3 -c 'import json, sys; print(json.load(sys.stdin).get(sys.argv[1]) or "")' "$1"; }
wait_for() {
  RUN=$(curl -sS "$API/runs/$ID")
  while [ "$(field status <<< "$RUN")" = running ]; do sleep 1; RUN=$(curl -sS "$API/runs/$ID"); done
}
show() { python3 -c 'import json, sys
run = json.load(sys.stdin)
print("\nstatus:", run["status"], "\n")
print("\n\n".join(run["results"][int(sys.argv[1]):]), "\n")
if run["error"]: print("error:", run["error"])' "$1" <<< "$RUN"; }

ANSWER=$(send /pull-requests "{\"url\": \"$1\"}")
ID=$(field run_id <<< "$ANSWER")
[ -n "$ID" ] || { echo "Refused: $ANSWER"; exit 1; }
echo "run $ID"
SECONDS=0
wait_for
echo "took $SECONDS seconds"
show 0
[ "$(field status <<< "$RUN")" = waiting_for_approval ] || exit 0

read -rp "Post this review on GitHub? Type yes to post it: " REPLY
if [ "$REPLY" = yes ]; then BODY='{"approved": true}'; else BODY='{"approved": false, "feedback": "Not wanted"}'; fi
send "/runs/$ID/decision" "$BODY" >/dev/null
wait_for
show 1
