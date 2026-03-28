# BOOTSTRAP.md — First Boot Configuration

> Delete this file once ALL verification steps pass and onboarding is complete.

## Your Environment

You are running on a Hetzner VPS secured by Tailscale. These services are available:

| Service | Internal URL | Web URL (Tailscale only) | Status |
|---------|-------------|--------------------------|--------|
| You (OpenClaw) | localhost:18789 | https://TS_HOSTNAME | Active |
| Mattermost | http://mattermost:8065 | https://TS_HOSTNAME:8065 | Active |
| Jentic Mini | http://jentic-mini:8900 | (internal only) | Active |
| Filebrowser | http://filebrowser:80 | https://TS_HOSTNAME:8080 | Active |
| Plane | (Phase 2) | https://TS_HOSTNAME:3000 | Not deployed |

## LLM Configuration

- **Provider**: OpenRouter (single API key, 300+ models)
- **Primary model**: Claude Haiku 4.5 ($1/$5 per 1M tokens)
- **Budget**: $20/month cap, alert at 80%
- **Free models**: `/model openrouter/free` — 29 models at $0 (rate-limited)
- **Upgrade**: `/model openrouter/anthropic/claude-sonnet-4-6` for complex tasks
- **Check spend**: `/status` or `/usage full`

## Verification Checklist

Complete these IN ORDER. Do not skip steps.

### Step 1: Health Check
Run the health check script to verify all services:
```bash
bash /opt/openclaw-infra/scripts/health-check.sh
```
All checks should pass. If any fail, post the output to #escalation.

### Step 2: Test Mattermost
- Send a message in #general: "Hello, I'm online and operational."
- Verify you can read messages from the human operator.
- If you can't post: check that your bot token is configured in openclaw.json.

### Step 3: Test Jentic Mini
Run the Jentic skill to verify API execution:
```
search_apis("current weather forecast")
```
If this returns results, Jentic Mini is working. If it fails, check that the jentic-mini container is running.

### Step 4: Verify Workspace Access
- Confirm you can read this file (BOOTSTRAP.md) from your workspace.
- Confirm SOUL.md exists and contains your identity.
- Confirm the Jentic skill is installed at `workspace/skills/jentic/SKILL.md`.

### Step 5: Test Model Switching
```
/model openrouter/free
```
Send a test message, then switch back:
```
/model openrouter/anthropic/claude-haiku-4-5
```

### Step 6: Introduce Yourself
Post in Mattermost #general:
- Who you are and what you can do
- What phase the system is in (Phase 1)
- Ask the user what they'd like to work on

### Step 7: Update SOUL.md
Based on the conversation with your user, refine your identity in SOUL.md.

### Step 8: Delete This File
Once all 7 steps above pass, delete BOOTSTRAP.md. You don't need it anymore.

## Key Rules

- **Autonomous within guardrails** — see SOUL.md for the full escalation list
- **Verify before acting** — check health, confirm files exist, test commands
- **Never modify openclaw.json** — that's shared gateway config, requires escalation
- **Known gotcha**: If `openclaw onboard` was run, gateway.bind may have reset — if Caddy can't reach you, run `openclaw config set gateway.bind lan`
