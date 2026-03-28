#!/usr/bin/env bash
# monitor-notify.sh — Run health check and post results to Mattermost
#
# Wraps health-check.sh. Posts to Mattermost via incoming webhook.
# Only posts failures by default. Use --always to post even on success.
#
# Prerequisites:
#   - MATTERMOST_WEBHOOK_URL in .env or as env var
#   - Incoming webhook created in Mattermost admin
#
# Usage:
#   bash scripts/monitor-notify.sh           # post only on failure
#   bash scripts/monitor-notify.sh --always  # always post
#
# Cron:
#   0 */4 * * * /opt/openclaw-infra/scripts/monitor-notify.sh >> /var/log/openclaw-monitor.log 2>&1

set -uo pipefail

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"

# Load env for webhook URL
if [[ -f "$REPO_DIR/.env" ]]; then
    set -a
    source "$REPO_DIR/.env"
    set +a
fi

WEBHOOK_URL="${MATTERMOST_WEBHOOK_URL:-}"
ALWAYS_POST=false
[[ "${1:-}" == "--always" ]] && ALWAYS_POST=true

if [[ -z "$WEBHOOK_URL" ]]; then
    echo "[$(date)] ERROR: MATTERMOST_WEBHOOK_URL not set in .env"
    exit 1
fi

# Run health check, capture output and exit code
HEALTH_OUTPUT=$(bash "$REPO_DIR/scripts/health-check.sh" 2>&1) || true
HEALTH_EXIT=${PIPESTATUS[0]:-$?}

# Build message
HOSTNAME=$(hostname)
TIMESTAMP=$(date '+%Y-%m-%d %H:%M:%S UTC')

if [[ $HEALTH_EXIT -eq 0 ]]; then
    ICON=":white_check_mark:"
    TITLE="Health Check PASSED"
    COLOR="#22c55e"
else
    ICON=":red_circle:"
    TITLE="Health Check FAILED"
    COLOR="#ef4444"
fi

# Only post on failure unless --always
if [[ $HEALTH_EXIT -ne 0 ]] || [[ "$ALWAYS_POST" == "true" ]]; then
    # Escape for JSON
    ESCAPED_OUTPUT=$(echo "$HEALTH_OUTPUT" | python3 -c 'import sys,json; print(json.dumps(sys.stdin.read()))')

    PAYLOAD=$(cat <<ENDJSON
{
  "username": "ops-monitor",
  "icon_emoji": ":robot:",
  "attachments": [{
    "color": "$COLOR",
    "title": "$ICON $TITLE — $HOSTNAME",
    "text": $ESCAPED_OUTPUT,
    "footer": "$TIMESTAMP"
  }]
}
ENDJSON
)

    HTTP_CODE=$(curl -fsS -o /dev/null -w "%{http_code}" -X POST \
      -H 'Content-Type: application/json' \
      -d "$PAYLOAD" \
      "$WEBHOOK_URL" 2>/dev/null || echo "000")

    if [[ "$HTTP_CODE" == "200" ]]; then
        echo "[$(date)] Notification sent to Mattermost (status: $TITLE)"
    else
        echo "[$(date)] ERROR: Failed to send notification to Mattermost (HTTP $HTTP_CODE)"
    fi
fi

exit $HEALTH_EXIT
