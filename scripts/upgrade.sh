#!/usr/bin/env bash
# upgrade.sh — Pull latest images and restart services
#
# Pulls new Docker images, recreates containers, and verifies health.
# Safe: does not touch data volumes or configuration.
#
# Usage: sudo bash scripts/upgrade.sh

set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"

echo "[$(date)] Starting upgrade..."

cd "$REPO_DIR"

# Pull latest images
echo "  Pulling images..."
docker compose pull

# Recreate containers with new images (volumes preserved)
echo "  Recreating containers..."
docker compose up -d --remove-orphans

# Wait for services
echo "  Waiting for services..."
sleep 10

# Re-apply model + budget + gateway config (may reset on image upgrade)
echo "  Re-applying OpenClaw configuration..."
bash scripts/configure-openclaw.sh

# Run health check
echo "  Running health check..."
bash scripts/health-check.sh

echo "[$(date)] Upgrade complete."
