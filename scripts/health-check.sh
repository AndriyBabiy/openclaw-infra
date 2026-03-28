#!/usr/bin/env bash
# health-check.sh — Verify all platform services are running and reachable
#
# Returns exit 0 if all healthy, exit 1 if any failures.
# Designed to be called by the Ops agent cron job or manually.
#
# Usage: bash scripts/health-check.sh

set -uo pipefail

FAIL=0
RESULTS=""

check() {
    local name="$1"
    local cmd="$2"
    if eval "$cmd" &>/dev/null; then
        RESULTS+="  ✓ ${name}\n"
    else
        RESULTS+="  ✗ ${name} — FAILED\n"
        FAIL=1
    fi
}

echo "── Health Check $(date) ──"

# Container status
check "OpenClaw container"    "docker inspect -f '{{.State.Status}}' openclaw 2>/dev/null | grep -q running"
check "Mattermost container"  "docker inspect -f '{{.State.Status}}' mattermost 2>/dev/null | grep -q running"
check "MM Postgres container" "docker inspect -f '{{.State.Status}}' mm-postgres 2>/dev/null | grep -q running"
check "Jentic Mini container" "docker inspect -f '{{.State.Status}}' jentic-mini 2>/dev/null | grep -q running"
check "Filebrowser container" "docker inspect -f '{{.State.Status}}' filebrowser 2>/dev/null | grep -q running"
check "Caddy container"       "docker inspect -f '{{.State.Status}}' caddy 2>/dev/null | grep -q running"
check "Orchestrator container" "docker inspect -f '{{.State.Status}}' agent-orchestrator 2>/dev/null | grep -q running"

# API endpoints — use docker exec where curl is available, host-side curl otherwise
check "OpenClaw healthz"     "docker exec openclaw curl -fsS http://127.0.0.1:18789/healthz"
MM_IP=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' mattermost 2>/dev/null || echo "")
if [[ -n "$MM_IP" ]]; then
    check "Mattermost ping" "curl -fsS http://${MM_IP}:8065/api/v4/system/ping"
else
    check "Mattermost ping" "false"
fi

# Orchestrator API health
ORCH_IP=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' agent-orchestrator 2>/dev/null || echo "")
if [[ -n "$ORCH_IP" ]]; then
    check "Orchestrator health" "curl -fsS http://${ORCH_IP}:8901/health"
else
    check "Orchestrator health" "false"
fi

# Disk space (alert if >85%)
DISK_USAGE=$(df / --output=pcent | tail -1 | tr -d ' %')
if [[ "$DISK_USAGE" -lt 85 ]]; then
    RESULTS+="  ✓ Disk usage: ${DISK_USAGE}%\n"
else
    RESULTS+="  ✗ Disk usage: ${DISK_USAGE}% — HIGH\n"
    FAIL=1
fi

# Memory (alert if <500MB free)
MEM_FREE=$(free -m | awk '/^Mem:/{print $7}')
if [[ "$MEM_FREE" -gt 500 ]]; then
    RESULTS+="  ✓ Memory available: ${MEM_FREE}MB\n"
else
    RESULTS+="  ✗ Memory available: ${MEM_FREE}MB — LOW\n"
    FAIL=1
fi

# Tailscale
check "Tailscale connected" "tailscale status &>/dev/null"

echo -e "$RESULTS"

if [[ $FAIL -eq 0 ]]; then
    echo "── All checks passed ──"
    exit 0
else
    echo "── FAILURES DETECTED ──"
    exit 1
fi
