# OpenClaw Multi-Agent Platform

Self-hosted AI agent organization on Hetzner Cloud. Agents develop software, manage operations, communicate via Mattermost, and track work in Plane — autonomously within guardrails.

## Architecture

```
Your Devices (laptop, phone, tablet)
    │ Tailscale mesh (WireGuard, zero public ports)
    ▼
Hetzner CX33 (4 vCPU, 8GB RAM, €5.49/mo)
    ├── Caddy (:443) — TLS termination with Tailscale certs
    ├── OpenClaw — AI agent gateway (multi-agent)
    ├── Mattermost (:8065) — Team chat (agent ↔ agent ↔ human)
    ├── Plane (:3000) — Project management (Phase 2)
    ├── Jentic Mini — API execution (credential-isolated)
    ├── Filebrowser (:8080) — Workspace web UI
    └── Dual-layer iptables (DOCKER-USER + INPUT)
```

## Quick Start (Phase 1)

```bash
# 1. Clone to VPS
git clone <this-repo> /opt/openclaw-infra
cd /opt/openclaw-infra

# 2. Configure secrets
cp .env.example .env
nano .env   # fill in API keys, passwords, hostname

# 3. Run setup
sudo bash scripts/setup.sh

# 4. Access (from any Tailscale device)
# OpenClaw:    https://your-vps.tailnet.ts.net
# Mattermost:  https://your-vps.tailnet.ts.net:8065
# Filebrowser: https://your-vps.tailnet.ts.net:8080
```

## Phased Rollout

| Phase | What | When |
|-------|------|------|
| **Phase 1** | Single agent + Mattermost | Week 1-2 |
| **Phase 2** | Add Plane + PM agent | Week 3-4 |
| **Phase 3** | Add Dev + QA agents | Week 5-7 |
| **Phase 4** | Add Ops agent + full autonomy | Week 8-10 |

## Operational Scripts

| Script | Purpose | Schedule |
|--------|---------|----------|
| `scripts/setup.sh` | Phase 1 bootstrap | Once |
| `scripts/health-check.sh` | Service health verification | Every 4 hours (Ops agent) |
| `scripts/backup.sh` | DB + workspace backup | Daily 2am |
| `scripts/renew-certs.sh` | Tailscale TLS cert renewal | Monthly |
| `scripts/upgrade.sh` | Pull new images + restart | As needed |

## Cost

| Component | Monthly |
|-----------|---------|
| Hetzner CX33 | €5.49 |
| Hetzner backup | €1.10 |
| Everything else | $0 (self-hosted / free tier) |
| API tokens (variable) | $0-40 |
| **Fixed total** | **~$7/month** |

## Governance

- **Git**: Source of truth for infrastructure
- **Plane**: Source of truth for operations
- **Agents**: Autonomous within guardrails (routine = auto, destructive = escalate)

See the [full plan](.claude/plans/) for detailed architecture documentation.
