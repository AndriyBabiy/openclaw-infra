# Integration Document: OpenClaw + Daytona Sub-Agent Pipeline

> Shareable reference for aligning `giveago_daytona` (OpenClaw infra) with `t0asty/daytona-market-research` (report dashboard).

## Architecture

```
User @mentions @claw-agent in Mattermost Town Square
    |
    v
OpenClaw Gateway (main agent, Kimi K2.5 via OpenRouter)
    | Parses intent: "run SEO research for example.com"
    |
    v
POST http://agent-orchestrator:8901/seo/research
    | { "domain": "example.com", "seed_keywords": [...] }
    |
    v
Agent Orchestrator (FastAPI :8901)
    | Initializes Daytona client (API key from env)
    | Creates sandboxes for each pipeline stage
    |
    |-- Stage 1: keyword_research (Daytona sandbox)
    |-- Stage 2: serp_analysis (depends on stage 1)
    |-- Stages 3/4/5: PARALLEL
    |   |-- competitor_analysis
    |   |-- content_audit
    |   +-- technical_seo
    +-- Stage 6: assessment (aggregates all)
            |
            v
    merge_findings() + render_report() -> Markdown report
    Post to Mattermost thread + save to findings volume
```

## Credential Flow

Uses direct env vars (matching `daytona_runner.py` pattern):

```python
from daytona_sdk import Daytona, DaytonaConfig

daytona = Daytona(DaytonaConfig(
    api_key=os.environ["DAYTONA_API_KEY"],
    api_url=os.environ.get("DAYTONA_API_URL", "https://app.daytona.io/api"),
    target=os.environ.get("DAYTONA_TARGET", "us"),
))
```

## Sandbox Lifecycle

Each sub-agent stage:
1. Create sandbox from `seo-agent-v1` snapshot
2. Upload stage script + `common.py` + `requirements.txt` + `input.json`
3. `pip install -q -r requirements.txt`
4. `python stage_name.py` (timeout: 300s)
5. Parse AgentFinding JSON from stdout
6. Delete sandbox

## AgentFinding JSON Contract

Shared schema between both repos (see `report_gen/models.py`):

```json
{
  "schema_version": 1,
  "source_role": "keyword_research",
  "headline": "42 high-intent keywords discovered",
  "metrics": [{"name": "Keywords Found", "value": 42}],
  "recommendations": [{"title": "Target long-tail queries", "rationale": "...", "priority": 5}],
  "evidence": ["Google Suggest returned 42 unique terms"],
  "confidence": 0.8
}
```

Our orchestrator produces these. The dashboard's `merge_findings()` consumes them.

## Pipeline Stages

| # | Stage | Mode | Input |
|---|-------|------|-------|
| 1 | keyword_research | Sequential | domain, seed_keywords, locale |
| 2 | serp_analysis | Sequential | domain, keywords from stage 1 |
| 3 | competitor_analysis | Parallel | domain, competitors, serp_data |
| 4 | content_audit | Parallel | domain, max_pages |
| 5 | technical_seo | Parallel | domain |
| 6 | assessment | Sequential | domain, all prior findings |

## Adding New Agent Types

1. Add role to `orchestrator/credential_scope.py`
2. Create agent scripts dir (same pattern: read input.json, output AgentFinding)
3. Create Daytona snapshot for the role
4. Add API route in orchestrator
5. Wire into OpenClaw multi-agent routing

## Environment Variables

```
DAYTONA_API_KEY=dtn_...
DAYTONA_API_URL=https://app.daytona.io/api
DAYTONA_TARGET=us
DAYTONA_SNAPSHOT_NAME=seo-agent-v1
OPENROUTER_API_KEY=sk-or-v1-...
MM_BOT_TOKEN=<mattermost-bot-token>
SEO_MM_WEBHOOK_URL=<mattermost-webhook-url>
```

## Key Differences Between Repos

| Aspect | This repo (orchestrator/) | Teammate (daytona_runner.py) |
|--------|--------------------------|------------------------------|
| Credentials | Direct env vars | Direct env vars |
| API server | FastAPI :8901 | FastAPI :8000 with SSE |
| Notification | Mattermost threads | SSE to React frontend |
| Agent scripts | /app/seo-agents/ (Docker) | seo_agents/ (relative) |
| Findings | /data/findings/ volume | examples/fixtures/ |
| Import name | daytona_sdk | daytona (older SDK) |
