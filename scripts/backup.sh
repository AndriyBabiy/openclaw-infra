#!/usr/bin/env bash
# backup.sh — Backup OpenClaw workspace, Mattermost DB, and Plane DB
#
# Creates timestamped backups in /opt/openclaw/backups/
# Retention: 7 daily, 4 weekly (managed by cleanup at end)
#
# Usage: sudo bash scripts/backup.sh
# Cron:  0 2 * * * /opt/openclaw-infra/scripts/backup.sh >> /var/log/openclaw-backup.log 2>&1

set -euo pipefail

BACKUP_DIR="/opt/openclaw/backups"
TIMESTAMP=$(date +%Y%m%d-%H%M%S)
DAY_OF_WEEK=$(date +%u)
BACKUP_PATH="${BACKUP_DIR}/${TIMESTAMP}"

mkdir -p "$BACKUP_PATH"

echo "[$(date)] Starting backup..."

# ── 1. OpenClaw config + workspace ────────────────────────────
echo "  Backing up OpenClaw workspace..."
tar czf "${BACKUP_PATH}/openclaw-workspace.tar.gz" \
  -C /opt/openclaw config workspace 2>/dev/null || echo "  WARN: workspace backup failed"

# ── 2. Mattermost PostgreSQL ──────────────────────────────────
echo "  Backing up Mattermost database..."
docker exec mm-postgres pg_dump -U mmuser mattermost \
  | gzip > "${BACKUP_PATH}/mattermost-db.sql.gz" 2>/dev/null || echo "  WARN: MM DB backup failed"

# ── 3. Plane PostgreSQL (if running — Phase 2+) ──────────────
if docker ps --format '{{.Names}}' | grep -q plane-postgres; then
    echo "  Backing up Plane database..."
    docker exec plane-postgres pg_dump -U plane plane \
      | gzip > "${BACKUP_PATH}/plane-db.sql.gz" 2>/dev/null || echo "  WARN: Plane DB backup failed"
else
    echo "  Plane not running — skipping"
fi

# ── 4. Agent Orchestrator state ─────────────────────────────
echo "  Backing up orchestrator sandbox registry..."
docker exec agent-orchestrator cat /app/sandbox_registry.json \
  > "${BACKUP_PATH}/orchestrator-state.json" 2>/dev/null || echo "  INFO: no orchestrator state to backup"

# ── 4b. SEO research findings ──────────────────────────────
echo "  Backing up SEO findings..."
docker cp agent-orchestrator:/data/findings "${BACKUP_PATH}/seo-findings" 2>/dev/null || echo "  INFO: no SEO findings to backup"

# ── 5. Docker Compose config ─────────────────────────────────
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
echo "  Backing up Docker Compose config..."
cp "${REPO_DIR}/docker-compose.yml" "${BACKUP_PATH}/" 2>/dev/null || true
cp "${REPO_DIR}/.env" "${BACKUP_PATH}/env.bak" 2>/dev/null && chmod 600 "${BACKUP_PATH}/env.bak" || true

# ── 6. Cleanup old backups ────────────────────────────────────
echo "  Cleaning up old backups..."
# Keep last 7 daily backups
ls -dt "${BACKUP_DIR}"/*/ 2>/dev/null | tail -n +8 | while read -r dir; do
    # Keep weekly backups (Sunday = day 7) for 4 weeks
    dir_date=$(basename "$dir" | cut -d'-' -f1-3)
    dir_age_days=$(( ($(date +%s) - $(date -d "${dir_date:0:4}-${dir_date:4:2}-${dir_date:6:2}" +%s 2>/dev/null || echo 0)) / 86400 ))
    if [[ $dir_age_days -gt 28 ]]; then
        rm -rf "$dir"
        echo "    Removed: $(basename "$dir")"
    fi
done

# ── Summary ───────────────────────────────────────────────────
BACKUP_SIZE=$(du -sh "$BACKUP_PATH" 2>/dev/null | cut -f1)
echo "[$(date)] Backup complete: ${BACKUP_PATH} (${BACKUP_SIZE})"
