# CLAUDE.md — Instructions for Claude Code

## What This Repo Is

`openclaw-infra` is the infrastructure-as-code repository for a self-hosted multi-agent AI platform running on Hetzner Cloud. It manages:

- Docker Compose stack (OpenClaw, Mattermost, Plane, Caddy, Jentic Mini, Filebrowser)
- Dual-layer iptables firewall (Docker-aware)
- Tailscale TLS certificate management
- Agent role definitions (SOUL.md, AGENTS.md per agent)
- Operational scripts (backup, health-check, upgrade, cert renewal)

## Architecture

- **VPS**: Hetzner CX33 (4 vCPU, 8GB RAM), Ubuntu 24.04
- **Network**: Tailscale mesh (zero public ports)
- **Reverse proxy**: Caddy with Tailscale TLS certs
- **LLM**: OpenRouter (300+ models, single API key)
- **API execution**: Jentic Mini (credential-isolated sidecar)
- **Chat**: Mattermost (self-hosted, agent communication hub)
- **Project management**: Plane (self-hosted, MCP-integrated)

## Key Files

- `docker-compose.yml` — full service stack
- `.env` — secrets (NEVER commit, use .env.example as template)
- `caddy/Caddyfile` — reverse proxy + TLS config
- `scripts/setup.sh` — Phase 1 VPS bootstrap
- `scripts/health-check.sh` — service health verification
- `agents/` — per-agent SOUL.md and AGENTS.md

## Conventions

- All services bind to 127.0.0.1 or container network only — Caddy is the sole external entrypoint
- Firewall uses iptables DOCKER-USER chain, NOT UFW (Docker bypasses UFW)
- Agent templates use `{{VARIABLE}}` placeholders
- Scripts are idempotent — safe to re-run

## Phased Rollout

- **Phase 1**: OpenClaw + Mattermost + single agent (current)
- **Phase 2**: Add Plane + PM agent
- **Phase 3**: Add Dev + QA agents
- **Phase 4**: Add Ops agent + full autonomy

## When Making Changes

- Always edit docker-compose.yml and commit — never `docker run` ad-hoc containers
- Test health after any change: `bash scripts/health-check.sh`
- After modifying iptables: `netfilter-persistent save` and update `iptables/rules.v4`
- After adding Mattermost accounts: full gateway restart required (hot-reload doesn't create new WebSocket connections)
