#!/usr/bin/env bash
# renew-certs.sh — Renew Tailscale TLS certificates and restart Caddy
#
# Tailscale certs expire ~90 days. Run monthly via cron or Ops agent.
#
# Usage: sudo bash scripts/renew-certs.sh
# Cron:  0 3 1 * * /opt/openclaw-infra/scripts/renew-certs.sh >> /var/log/openclaw-certs.log 2>&1

set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
CERTS_DIR="${REPO_DIR}/caddy/certs"

TS_HOSTNAME=$(tailscale status --json 2>/dev/null \
  | python3 -c "import json,sys; print(json.load(sys.stdin)['Self']['DNSName'].rstrip('.'))" 2>/dev/null || echo "")

if [[ -z "$TS_HOSTNAME" ]]; then
    echo "[$(date)] ERROR: Could not determine Tailscale hostname"
    exit 1
fi

echo "[$(date)] Renewing TLS certificate for $TS_HOSTNAME..."

if tailscale cert --cert-file "${CERTS_DIR}/${TS_HOSTNAME}.crt" \
                  --key-file "${CERTS_DIR}/${TS_HOSTNAME}.key" \
                  "$TS_HOSTNAME"; then
    echo "[$(date)] Certificate renewed. Restarting Caddy..."
    cd "$REPO_DIR"
    docker compose restart caddy
    echo "[$(date)] Caddy restarted. Done."
else
    echo "[$(date)] ERROR: Certificate renewal failed"
    exit 1
fi
