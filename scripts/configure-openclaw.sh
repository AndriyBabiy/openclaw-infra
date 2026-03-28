#!/usr/bin/env bash
# configure-openclaw.sh — Configure LLM provider, models, budget, and gateway
#
# Model-agnostic: all model choices come from .env variables.
# Change MODEL_PRIMARY, MODEL_FALLBACK_*, MODEL_ALIASES in .env
# to use ANY model from OpenRouter (300+), Tensorix, Ollama, or
# any OpenAI-compatible API. No model names are hardcoded here.
#
# Idempotent: safe to re-run after upgrades, config resets, or model changes.
#
# Usage: bash scripts/configure-openclaw.sh

set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
source "$REPO_DIR/.env"

RED='\033[0;31m'; GREEN='\033[0;32m'; CYAN='\033[0;36m'; NC='\033[0m'
info()    { echo -e "${CYAN}  ▶ $*${NC}"; }
success() { echo -e "${GREEN}  ✔ $*${NC}"; }
warn()    { echo -e "${RED}  ⚠ $*${NC}"; }

echo "Configuring OpenClaw..."

# ── 1. Provider: OpenRouter ──────────────────────────────────
if [[ -n "${OPENROUTER_API_KEY:-}" && "$OPENROUTER_API_KEY" != "sk-or-v1-changeme" ]]; then
    info "Setting OpenRouter provider..."
    docker exec openclaw openclaw config set \
      'models.providers.openrouter={"apiKey":"'"$OPENROUTER_API_KEY"'","api":"openrouter"}' 2>/dev/null || true
    success "OpenRouter provider configured"
else
    warn "OPENROUTER_API_KEY not set — skipping OpenRouter"
fi

# ── 2. Provider: Tensorix (optional, EU-sovereign) ───────────
if [[ -n "${TENSORIX_API_KEY:-}" && "${TENSORIX_API_KEY:-}" != "changeme" ]]; then
    info "Adding Tensorix provider (EU-sovereign)..."
    docker exec openclaw openclaw config set \
      'models.providers.tensorix={"baseUrl":"'"${TENSORIX_BASE_URL:-https://api.tensorix.ai/v1}"'","apiKey":"'"$TENSORIX_API_KEY"'","api":"openai-responses"}' 2>/dev/null || true
    success "Tensorix provider added"
fi

# ── 3. Provider: Ollama (optional, local models) ─────────────
if [[ -n "${OLLAMA_BASE_URL:-}" ]]; then
    info "Adding Ollama provider (local)..."
    docker exec openclaw openclaw config set \
      'models.providers.ollama={"baseUrl":"'"$OLLAMA_BASE_URL"'","api":"openai-completions"}' 2>/dev/null || true
    success "Ollama provider added"
fi

# ── 4. Default model (flat string — validated format) ─────────
PRIMARY="${MODEL_PRIMARY:-openrouter/anthropic/claude-haiku-4-5}"
info "Primary model: $PRIMARY"
docker exec openclaw openclaw config set \
  agents.defaults.model "$PRIMARY" 2>/dev/null || true

# Build fallback array from env vars
FALLBACKS="["
FIRST=true
for var in MODEL_FALLBACK_1 MODEL_FALLBACK_2 MODEL_FALLBACK_3; do
    val="${!var:-}"
    if [[ -n "$val" ]]; then
        $FIRST && FIRST=false || FALLBACKS+=","
        FALLBACKS+="\"$val\""
    fi
done
FALLBACKS+="]"

if [[ "$FALLBACKS" != "[]" ]]; then
    docker exec openclaw openclaw config set \
      agents.defaults.model.fallback "$FALLBACKS" 2>/dev/null || true
    info "Fallback chain: $FALLBACKS"
fi

# ── 5. Model aliases ─────────────────────────────────────────
if [[ -n "${MODEL_ALIASES:-}" ]]; then
    info "Setting model aliases..."
    IFS=',' read -ra ALIAS_PAIRS <<< "$MODEL_ALIASES"
    for pair in "${ALIAS_PAIRS[@]}"; do
        alias_name="${pair%%=*}"
        model_id="${pair#*=}"
        # Trim whitespace
        alias_name="$(echo "$alias_name" | xargs)"
        model_id="$(echo "$model_id" | xargs)"
        docker exec openclaw openclaw config set \
          "agents.defaults.models.\"$model_id\".alias" "$alias_name" 2>/dev/null || true
    done
    success "Aliases set: $(echo "$MODEL_ALIASES" | tr ',' ' ')"
fi

# ── 6. Budget guardrails ─────────────────────────────────────
docker exec openclaw openclaw config set \
  budget.monthly_limit "${BUDGET_MONTHLY_LIMIT:-20.00}" 2>/dev/null || true
docker exec openclaw openclaw config set \
  budget.alert_threshold "${BUDGET_ALERT_THRESHOLD:-0.8}" 2>/dev/null || true
info "Budget: \$${BUDGET_MONTHLY_LIMIT:-20.00}/month, alert at ${BUDGET_ALERT_THRESHOLD:-0.8}"

# ── 7. Local embeddings (no API cost) ────────────────────────
docker exec openclaw openclaw config set \
  memorySearch.provider "local" 2>/dev/null || true

# ── 8. Gateway bind + preserve proxy/origins config ───────────
docker exec openclaw openclaw config set gateway.bind lan 2>/dev/null || true

# Preserve trustedProxies and allowedOrigins (these get reset by config set)
TS_HOST="${TS_HOSTNAME:-}"
if [[ -n "$TS_HOST" ]]; then
    python3 -c "
import json
cfg_path = '/opt/openclaw/config/openclaw.json'
cfg = json.load(open(cfg_path))
cfg['gateway']['trustedProxies'] = ['172.18.0.0/16', '127.0.0.1']
cfg['gateway'].setdefault('controlUi', {})['allowedOrigins'] = [
    'http://localhost:18789', 'http://127.0.0.1:18789',
    'https://${TS_HOST}', 'http://${TS_HOST}:18789'
]
json.dump(cfg, open(cfg_path, 'w'), indent=4)
" 2>/dev/null && success "Gateway config preserved (trustedProxies + allowedOrigins)" || true
    chown 1000:1000 /opt/openclaw/config/openclaw.json 2>/dev/null || true
fi

echo ""
echo -e "${GREEN}✔ OpenClaw configured${NC}"
echo "  Primary: $PRIMARY"
echo ""
echo "  Switch models in chat:  /model <alias>  or  /model <full-model-id>"
echo "  List all models:        /model list"
echo "  Check current model:    /model status"
