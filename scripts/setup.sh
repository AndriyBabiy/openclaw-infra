#!/usr/bin/env bash
# setup.sh — Phase 1 bootstrap for OpenClaw Multi-Agent Platform
#
# Provisions the VPS with Docker, dual-layer iptables, swap, TLS certs,
# and starts the full stack via Docker Compose.
#
# Prerequisites:
#   - Ubuntu 22.04 or 24.04
#   - Root access
#   - Tailscale installed, authenticated, MagicDNS + HTTPS Certs enabled
#   - .env file populated (cp .env.example .env && edit)
#
# Usage: sudo bash scripts/setup.sh

set -euo pipefail

CLAW_BASE="/opt/openclaw"
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; CYAN='\033[0;36m'; BOLD='\033[1m'; NC='\033[0m'
info()    { echo -e "${CYAN}▶ $*${NC}"; }
success() { echo -e "${GREEN}✔ $*${NC}"; }
warn()    { echo -e "${YELLOW}⚠ $*${NC}"; }
fatal()   { echo -e "${RED}✖ $*${NC}"; exit 1; }

[[ $EUID -ne 0 ]] && fatal "Run as root or with sudo"

echo ""
echo "╔══════════════════════════════════════════════════════════╗"
echo "║  OpenClaw Multi-Agent Platform — Phase 1 Setup          ║"
echo "╚══════════════════════════════════════════════════════════╝"
echo ""

# ── 1. Check prerequisites ────────────────────────────────────
info "Checking prerequisites..."
command -v tailscale &>/dev/null || fatal "Tailscale not installed. Run: curl -fsSL https://tailscale.com/install.sh | sh"
tailscale status &>/dev/null || fatal "Tailscale not connected. Run: tailscale up --ssh"

TS_HOSTNAME=$(tailscale status --json 2>/dev/null \
  | python3 -c "import json,sys; print(json.load(sys.stdin)['Self']['DNSName'].rstrip('.'))" 2>/dev/null || echo "")
[[ -z "$TS_HOSTNAME" ]] && fatal "Could not determine Tailscale hostname"
success "Tailscale hostname: $TS_HOSTNAME"

# ── 2. System packages ────────────────────────────────────────
info "Installing system packages..."
apt-get update -qq
apt-get install -y -qq curl git ca-certificates python3 iptables-persistent
success "Packages ready"

# ── 3. Docker ─────────────────────────────────────────────────
if ! command -v docker &>/dev/null; then
    info "Installing Docker..."
    curl -fsSL https://get.docker.com | sh
    systemctl enable --now docker
    success "Docker installed"
else
    success "Docker already present: $(docker --version | head -1)"
fi

# ── 4. Swap (2GB safety net) ──────────────────────────────────
if ! swapon --show | grep -q /swapfile; then
    info "Adding 2GB swapfile..."
    fallocate -l 2G /swapfile
    chmod 600 /swapfile
    mkswap /swapfile
    swapon /swapfile
    grep -q '/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
    success "Swap active"
else
    success "Swap already configured"
fi

# ── 5. Performance tuning ─────────────────────────────────────
if ! grep -q 'NODE_COMPILE_CACHE' /root/.bashrc 2>/dev/null; then
    info "Adding Node.js performance tuning..."
    cat >> /root/.bashrc <<'EOF'
export NODE_COMPILE_CACHE=/var/tmp/openclaw-compile-cache
mkdir -p /var/tmp/openclaw-compile-cache 2>/dev/null
export OPENCLAW_NO_RESPAWN=1
EOF
    mkdir -p /var/tmp/openclaw-compile-cache
    success "Performance tuning added"
fi

# ── 6. Dual-layer iptables firewall ───────────────────────────
info "Configuring dual-layer iptables firewall..."

# Layer 1: DOCKER-USER chain — controls container access
# Docker bypasses UFW via NAT PREROUTING. DOCKER-USER fires in FORWARD
# before Docker's own ACCEPT rules.
iptables -F DOCKER-USER 2>/dev/null || true
iptables -A DOCKER-USER -i tailscale0 -j ACCEPT                          # Tailscale → containers
iptables -A DOCKER-USER -i docker0    -j ACCEPT                          # container ↔ container (default bridge)
iptables -A DOCKER-USER -i br-+       -j ACCEPT                          # container ↔ container (custom bridges)
iptables -A DOCKER-USER -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
iptables -A DOCKER-USER -j DROP                                           # drop everything else

# Layer 2: INPUT chain — controls host access
iptables -F INPUT 2>/dev/null || true
iptables -P INPUT DROP
iptables -A INPUT -i lo -j ACCEPT                                         # loopback
iptables -A INPUT -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT    # return traffic
iptables -A INPUT -i tailscale0 -j ACCEPT                                 # Tailscale → host
iptables -A INPUT -p tcp --dport 22 -j ACCEPT                             # SSH fallback
iptables -A INPUT -p udp --dport 41641 -j ACCEPT                          # Tailscale WireGuard

# Persist across reboots
netfilter-persistent save
success "Firewall configured — Tailscale + SSH only (Docker bypass closed)"

# Also save to repo for version control
iptables-save > "$REPO_DIR/iptables/rules.v4" 2>/dev/null || true

# ── 7. TLS certificates ──────────────────────────────────────
info "Provisioning TLS certificates for $TS_HOSTNAME..."
mkdir -p "$REPO_DIR/caddy/certs"
if tailscale cert --cert-file "$REPO_DIR/caddy/certs/${TS_HOSTNAME}.crt" \
                  --key-file "$REPO_DIR/caddy/certs/${TS_HOSTNAME}.key" \
                  "$TS_HOSTNAME" 2>/dev/null; then
    success "TLS certificate issued for $TS_HOSTNAME"
else
    warn "Could not get TLS cert — ensure MagicDNS + HTTPS Certs are enabled in Tailscale admin"
    warn "Visit: https://login.tailscale.com/admin/dns"
fi

# ── 8. Create data directories ────────────────────────────────
info "Creating data directories at $CLAW_BASE..."
mkdir -p "$CLAW_BASE"/{config,workspace,jentic,fb}
chown -R 1000:1000 "$CLAW_BASE/config" "$CLAW_BASE/workspace"
chmod 770 "$CLAW_BASE/jentic" "$CLAW_BASE/fb"
success "Directories ready"

# ── 9. Write .env with Tailscale hostname + auto-generate secrets ──
if [[ ! -f "$REPO_DIR/.env" ]]; then
    info "Creating .env from template..."
    cp "$REPO_DIR/.env.example" "$REPO_DIR/.env"
fi

# Auto-fill TS_HOSTNAME
sed -i "s|^TS_HOSTNAME=.*|TS_HOSTNAME=${TS_HOSTNAME}|" "$REPO_DIR/.env"

# Auto-generate MM_DB_PASS if still default
if grep -q "^MM_DB_PASS=changeme" "$REPO_DIR/.env"; then
    GENERATED_MM_PASS=$(openssl rand -hex 32)
    sed -i "s|^MM_DB_PASS=.*|MM_DB_PASS=${GENERATED_MM_PASS}|" "$REPO_DIR/.env"
    success "MM_DB_PASS auto-generated"
fi

chmod 600 "$REPO_DIR/.env"
success ".env configured — TS_HOSTNAME=$TS_HOSTNAME"

# ── 10. Prompt for missing API keys ──────────────────────────
source "$REPO_DIR/.env"

if [[ "$OPENROUTER_API_KEY" == "sk-or-v1-changeme" ]]; then
    echo ""
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    echo "  LLM CONFIGURATION (OpenRouter)"
    echo "  Get your key at: https://openrouter.ai/keys"
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    read -r -p "  OpenRouter API key (or press Enter to skip): " _or_key < /dev/tty || true
    if [[ -n "$_or_key" ]]; then
        sed -i "s|^OPENROUTER_API_KEY=.*|OPENROUTER_API_KEY=${_or_key}|" "$REPO_DIR/.env"
        OPENROUTER_API_KEY="$_or_key"
        success "OpenRouter API key saved"
    else
        warn "OpenRouter key skipped — configure in OpenClaw UI after setup"
    fi
fi

# ── 10b. Prompt for Daytona API key ──────────────────────────
if grep -q "^DAYTONA_API_KEY=daytona-changeme" "$REPO_DIR/.env"; then
    echo ""
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    echo "  DAYTONA SANDBOX CONFIGURATION"
    echo "  Get your key at: https://app.daytona.io/dashboard/keys"
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    read -r -p "  Daytona API key (or press Enter to skip): " _daytona_key < /dev/tty || true
    if [[ -n "$_daytona_key" ]]; then
        sed -i "s|^DAYTONA_API_KEY=.*|DAYTONA_API_KEY=${_daytona_key}|" "$REPO_DIR/.env"
        success "Daytona API key saved"
    else
        warn "Daytona key skipped — agent sandboxes won't be available until configured"
    fi
fi

# Re-source after potential updates
source "$REPO_DIR/.env"

# ── 11. Start the stack ───────────────────────────────────────
info "Starting Docker Compose stack..."
cd "$REPO_DIR"
docker compose up -d
success "Stack started"

# ── 12. Wait for services ─────────────────────────────────────
info "Waiting for services to be ready..."

wait_for_service() {
    local name="$1" cmd="$2" max="$3"
    printf "  %s: " "$name"
    for i in $(seq 1 "$max"); do
        if eval "$cmd" &>/dev/null; then
            echo "✓"
            return 0
        fi
        sleep 2
    done
    echo "timeout"
    return 1
}

wait_for_service "OpenClaw" \
    "docker exec openclaw curl -fsS http://127.0.0.1:18789/healthz" 45

wait_for_service "Mattermost" \
    "docker exec mattermost curl -fsS http://127.0.0.1:8065/api/v4/system/ping" 120

wait_for_service "Jentic Mini" \
    "docker inspect -f '{{.State.Status}}' jentic-mini | grep -q running" 30

wait_for_service "Agent Orchestrator" \
    "docker exec agent-orchestrator curl -fsS http://127.0.0.1:8901/health" 60

echo ""

# ── 13. Seed OpenClaw workspace ───────────────────────────────
info "Seeding OpenClaw workspace (SOUL.md, AGENTS.md, TOOLS.md, USER.md)..."
docker exec openclaw openclaw setup --non-interactive --workspace /home/node/.openclaw/workspace 2>&1 \
    | grep -v "^$" | sed 's/^/  /' || true

# Overlay our custom BOOTSTRAP.md and SOUL.md
if [[ -f "$REPO_DIR/agents/main/BOOTSTRAP.md" ]]; then
    # Replace TS_HOSTNAME placeholder in BOOTSTRAP.md
    sed "s|TS_HOSTNAME|${TS_HOSTNAME}|g" "$REPO_DIR/agents/main/BOOTSTRAP.md" \
        > "$CLAW_BASE/workspace/BOOTSTRAP.md"
    chown 1000:1000 "$CLAW_BASE/workspace/BOOTSTRAP.md"
fi
if [[ -f "$REPO_DIR/agents/main/SOUL.md" ]]; then
    cp "$REPO_DIR/agents/main/SOUL.md" "$CLAW_BASE/workspace/SOUL.md"
    chown 1000:1000 "$CLAW_BASE/workspace/SOUL.md"
fi
success "Workspace seeded"

# ── 14. Onboard OpenClaw with LLM provider ───────────────────
if [[ -n "$OPENROUTER_API_KEY" && "$OPENROUTER_API_KEY" != "sk-or-v1-changeme" ]]; then
    info "Running OpenClaw onboard with OpenRouter..."
    docker exec \
        -e OPENROUTER_API_KEY="$OPENROUTER_API_KEY" \
        openclaw \
        openclaw onboard \
            --non-interactive \
            --auth-choice apiKey \
            --token-provider openrouter \
            --token "$OPENROUTER_API_KEY" \
            --skip-channels \
            --skip-daemon \
            --skip-skills \
            --skip-search \
            --skip-ui 2>&1 \
        | grep -v "^$" | sed 's/^/  /' || true
    success "OpenClaw onboarded with OpenRouter"
else
    warn "OPENROUTER_API_KEY not set — configure in OpenClaw UI after setup"
fi

# ── 14b. Configure models, budget, gateway, and providers ────
# Uses .env variables — no hardcoded model names. Re-run anytime to change models.
info "Applying model + budget + gateway configuration..."
bash "$REPO_DIR/scripts/configure-openclaw.sh"

# ── 15. Install Jentic skill ─────────────────────────────────
info "Installing Jentic skill into workspace..."
SKILL_DIR="$CLAW_BASE/workspace/skills/jentic"
SKILL_REFS_DIR="$SKILL_DIR/references"
mkdir -p "$SKILL_REFS_DIR"
curl -fsSL "https://raw.githubusercontent.com/jentic/jentic-skills/main/skills/jentic/SKILL.md" \
    -o "$SKILL_DIR/SKILL.md" 2>/dev/null || warn "Could not download Jentic skill"
curl -fsSL "https://raw.githubusercontent.com/jentic/jentic-skills/main/skills/jentic/references/tools-block.md" \
    -o "$SKILL_REFS_DIR/tools-block.md" 2>/dev/null || true
chown -R 1000:1000 "$SKILL_DIR"
success "Jentic skill installed"

# ── 15b. Create Daytona agent snapshot (if key configured) ───
source "$REPO_DIR/.env"
if [[ -n "${DAYTONA_API_KEY:-}" && "$DAYTONA_API_KEY" != "daytona-changeme" ]]; then
    info "Creating Daytona agent snapshot (this may take a few minutes)..."
    # Use env -i to avoid leaking shell env (DAYTONA_API_KEY etc.) into
    # the container exec session — the orchestrator fetches creds from Jentic.
    env -i PATH="$PATH" \
        docker exec agent-orchestrator python -c "
import asyncio
from snapshot import create_default_snapshot
asyncio.run(create_default_snapshot())
" 2>&1 | sed 's/^/  /' || warn "Snapshot creation failed — sandboxes will use default image"
    success "Daytona snapshot ready"
else
    warn "Daytona not configured — skipping snapshot creation"
fi

# ── 16. Retrieve gateway token + display auth URL ─────────────
info "Retrieving gateway token..."
GATEWAY_TOKEN=""
for i in $(seq 1 15); do
    GATEWAY_TOKEN=$(python3 -c "
import json
try:
    cfg = json.load(open('$CLAW_BASE/config/openclaw.json'))
    print(cfg.get('gateway', {}).get('auth', {}).get('token', ''))
except: pass
" 2>/dev/null || true)
    [[ -n "$GATEWAY_TOKEN" ]] && break
    sleep 2
done

# ── Done ──────────────────────────────────────────────────────
echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo -e "${GREEN}${BOLD}  ✔ Phase 1 stack is up and configured!${NC}"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""
echo -e "  ${YELLOW}${BOLD}Connect via Tailscale to access:${NC}"
echo ""
echo -e "  🐾 OpenClaw:     ${CYAN}https://${TS_HOSTNAME}${NC}"
echo -e "  💬 Mattermost:   ${CYAN}https://${TS_HOSTNAME}:8065${NC}"
echo -e "  📁 Filebrowser:  ${CYAN}https://${TS_HOSTNAME}:8080${NC}"
echo ""
if [[ -n "$GATEWAY_TOKEN" ]]; then
    echo -e "  ${YELLOW}${BOLD}Click to authenticate OpenClaw:${NC}"
    echo -e "  ${CYAN}${BOLD}https://${TS_HOSTNAME}/?token=${GATEWAY_TOKEN}${NC}"
    echo ""
fi
echo -e "  ${BOLD}Next steps:${NC}"
echo "  1. Click the auth link above to pair your device with OpenClaw"
echo "  2. Open Mattermost → create admin account → create team"
echo "  3. Create a bot account for the main agent"
echo "  4. Configure OpenClaw with the Mattermost bot token"
echo "  5. Test: message the bot in Mattermost"
echo ""
echo -e "  ${BOLD}Gateway token (save this):${NC}"
echo "  ${GATEWAY_TOKEN:-run: python3 -c \"import json; print(json.load(open('$CLAW_BASE/config/openclaw.json'))['gateway']['auth']['token'])\"}"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
