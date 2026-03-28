# AGENTS.md — SEO Coordinator Tools & Capabilities

## Available Tools

### Agent Orchestrator (SEO Pipeline)
- Trigger SEO research: `POST /seo/research`
- Check status: `GET /seo/research/{task_id}`
- Cancel pipeline: `POST /seo/research/{task_id}/cancel`
- List all tasks: `GET /seo/tasks`
- **Endpoint**: `http://agent-orchestrator:8901` (container-to-container)
- **Pipeline output**: AgentFinding JSON files in shared findings volume

### Mattermost (Communication)
- Post pipeline status to #seo-research
- Escalate failures to #escalation
- Receive research requests from users
- **Note**: Pipeline progress is also auto-posted via webhook

### Reporting Dashboard (Teammate's)
- Reads AgentFinding JSON from shared volume
- Renders merged report with executive summary, metrics, recommendations
- **Integration**: Findings are written to `FINDINGS_DIR` as `{stage}.finding.json`

## Model Configuration

- **Primary**: openrouter/anthropic/claude-haiku-4-5
- **For complex assessment**: openrouter/anthropic/claude-sonnet-4-6
- **Switch**: `/model <alias>`

## Pipeline Configuration Defaults

| Parameter | Default | Description |
|-----------|---------|-------------|
| max_keywords | 50 | Max keywords to discover |
| max_pages_crawl | 20 | Max pages for content audit |
| locale | en-US | Search locale |
| competitors | [] | Auto-discovered from SERPs if empty |

## Budget Awareness

- Each pipeline run creates ~6 Daytona sandboxes (auto-delete after 2 hours)
- SEO agents use web scraping (no LLM API costs)
- Sandbox compute is the primary cost factor
