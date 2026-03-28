"""SEO & Marketing Research Pipeline — orchestrates agent stages in containers.

Default: runs stages in local Docker containers on the VPS (full web access).
Set USE_DAYTONA=1 to use Daytona Cloud sandboxes instead (for compute isolation).

Each stage: create container → mount scripts + input → execute → parse
AgentFinding JSON → destroy container → notify Mattermost thread.

Stages 3–7 run in parallel since they're independent of each other.
"""

import asyncio
import json
import logging
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from mattermost_notifier import MattermostNotifier

# Daytona imports are optional — only needed if USE_DAYTONA=1
try:
    from daytona_sdk import (
        CreateSandboxFromSnapshotParams,
        Daytona,
        DaytonaConfig,
        FileUpload,
    )
except ImportError:
    pass

from local_runner import HOST_MARKETING_SCRIPTS_DIR, run_local_stage

logger = logging.getLogger(__name__)

SCRIPTS_DIR = Path("/app/seo-agents")
MARKETING_SCRIPTS_DIR = Path("/app/marketing-agents")
FINDINGS_DIR = Path(os.environ.get("FINDINGS_DIR", "/data/findings"))

# Pipeline stage definitions — order matters for sequential stages
STAGES = [
    "keyword_research",
    "serp_analysis",
    "competitor_analysis",
    "content_audit",
    "technical_seo",
    "youtube_analysis",
    "organic_search_analysis",
    "assessment",
]

# Stages that can run in parallel (no dependency on each other)
PARALLEL_STAGES = {
    "competitor_analysis",
    "content_audit",
    "technical_seo",
    "youtube_analysis",
    "organic_search_analysis",
}

# Marketing stages use a different scripts directory
MARKETING_STAGES = {"youtube_analysis", "organic_search_analysis"}

# Agent persona metadata for Mattermost introduction/reporting
AGENT_META = {
    "keyword_research": {
        "emoji": ":mag:",
        "title": "Keyword Research",
        "desc": "Discovering high-intent keywords via Google Suggest",
    },
    "serp_analysis": {
        "emoji": ":chart_with_upwards_trend:",
        "title": "SERP Analysis",
        "desc": "Analyzing search positions and SERP features",
    },
    "competitor_analysis": {
        "emoji": ":crossed_swords:",
        "title": "Competitor Analysis",
        "desc": "Mapping competitor content gaps and strengths",
    },
    "content_audit": {
        "emoji": ":memo:",
        "title": "Content Audit",
        "desc": "Crawling sitemap and checking on-page SEO",
    },
    "technical_seo": {
        "emoji": ":wrench:",
        "title": "Technical SEO",
        "desc": "Checking site health — robots, HTTPS, speed, schema",
    },
    "youtube_analysis": {
        "emoji": ":movie_camera:",
        "title": "YouTube Analysis",
        "desc": "Analyzing YouTube channel presence and video metrics",
    },
    "organic_search_analysis": {
        "emoji": ":earth_americas:",
        "title": "Organic Search",
        "desc": "Evaluating organic search trends and content gaps",
    },
    "assessment": {
        "emoji": ":trophy:",
        "title": "SEO Assessment",
        "desc": "Cross-referencing all findings for executive summary",
    },
}


class PipelineTask:
    """Tracks the state of a running SEO research pipeline."""

    def __init__(self, task_id: str, config: dict[str, Any]):
        self.task_id = task_id
        self.config = config
        self.domain = config["domain"]
        self.status = "running"
        self.created_at = datetime.now(timezone.utc).isoformat()
        self.completed_at: str | None = None
        self.stages: dict[str, dict[str, Any]] = {}
        self.findings: dict[str, dict[str, Any]] = {}
        self.error: str | None = None
        self.dashboard_url: str | None = None
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    @property
    def cancelled(self) -> bool:
        return self._cancelled

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "domain": self.domain,
            "status": self.status,
            "created_at": self.created_at,
            "completed_at": self.completed_at,
            "stages": self.stages,
            "error": self.error,
            "dashboard_url": self.dashboard_url,
        }


# In-memory task registry
_tasks: dict[str, PipelineTask] = {}


def get_task(task_id: str) -> PipelineTask | None:
    return _tasks.get(task_id)


def list_tasks() -> list[dict[str, Any]]:
    return [t.to_dict() for t in _tasks.values()]


async def _get_daytona_client() -> Daytona:
    """Initialize Daytona client from environment variables.

    Daytona SDK requires a raw API key. Jentic Mini stores the credential
    for audit/broker purposes, but the orchestrator reads it from env.
    """
    return Daytona(DaytonaConfig(
        api_key=os.environ["DAYTONA_API_KEY"],
        api_url=os.environ.get("DAYTONA_API_URL", "https://app.daytona.io/api"),
        target=os.environ.get("DAYTONA_TARGET", "us"),
    ))


def _get_scripts_dir(stage_name: str) -> Path:
    """Return the scripts directory for a given stage."""
    return MARKETING_SCRIPTS_DIR if stage_name in MARKETING_STAGES else SCRIPTS_DIR


async def _run_stage(
    daytona_client: Any | None,
    task: PipelineTask,
    stage_name: str,
    input_data: dict[str, Any],
    notifier: MattermostNotifier,
) -> dict[str, Any] | None:
    """Run a single agent stage in a container.

    Uses local Docker by default (full web access for scraping).
    Set USE_DAYTONA=1 to use Daytona Cloud sandboxes instead.

    Returns the AgentFinding dict on success, None on failure.
    """
    if task.cancelled:
        return None

    meta = AGENT_META.get(stage_name, {"emoji": ":gear:", "title": stage_name, "desc": ""})
    use_daytona = os.environ.get("USE_DAYTONA", "").strip() == "1"
    scripts_dir = _get_scripts_dir(stage_name)

    task.stages[stage_name] = {"status": "running", "started_at": datetime.now(timezone.utc).isoformat()}

    # Introduce the agent persona
    await notifier.notify_agent_deployed(stage_name, meta["emoji"], meta["title"], meta["desc"])
    logger.info("[%s] Stage '%s' starting (%s)", task.task_id, stage_name, "daytona" if use_daytona else "local-docker")

    try:
        if use_daytona and daytona_client:
            finding = await _run_stage_daytona(daytona_client, task.task_id, stage_name, input_data, scripts_dir)
        else:
            host_dir = HOST_MARKETING_SCRIPTS_DIR if stage_name in MARKETING_STAGES else None
            finding = await run_local_stage(stage_name, scripts_dir, input_data, FINDINGS_DIR, host_scripts_dir=host_dir)

        if finding:
            task.stages[stage_name] = {
                "status": "completed",
                "completed_at": datetime.now(timezone.utc).isoformat(),
                "headline": finding.get("headline", ""),
            }
            task.findings[stage_name] = finding
            # Post finding with agent persona
            await notifier.notify_agent_finding(stage_name, meta["emoji"], meta["title"], finding)
            logger.info("[%s] Stage '%s' completed: %s", task.task_id, stage_name, finding.get("headline", ""))
            return finding
        else:
            raise RuntimeError("Stage returned no finding")

    except Exception as exc:
        error_msg = str(exc)
        task.stages[stage_name] = {
            "status": "failed",
            "error": error_msg[:500],
            "completed_at": datetime.now(timezone.utc).isoformat(),
        }
        await notifier.reply(
            f"{meta['emoji']} **{meta['title']}** :x: failed\n"
            f"```\n{error_msg[:500]}\n```"
        )
        logger.error("[%s] Stage '%s' failed: %s", task.task_id, stage_name, error_msg)
        return None


async def _run_stage_daytona(
    daytona: Any,
    task_id: str,
    stage_name: str,
    input_data: dict[str, Any],
    scripts_dir: Path | None = None,
) -> dict[str, Any] | None:
    """Run a stage in a Daytona Cloud sandbox (used when USE_DAYTONA=1)."""
    scripts_dir = scripts_dir or SCRIPTS_DIR
    script_path = scripts_dir / f"{stage_name}.py"
    common_path = scripts_dir / "common.py"
    reqs_path = scripts_dir / "requirements.txt"

    if not script_path.exists():
        raise RuntimeError(f"Script not found: {script_path}")

    snapshot_name = os.environ.get("SEO_SNAPSHOT_NAME", "seo-agent-v1")
    agent_role = "marketing" if stage_name in MARKETING_STAGES else "seo"
    sandbox = None
    try:
        sandbox = await asyncio.to_thread(
            daytona.create,
            CreateSandboxFromSnapshotParams(
                snapshot=snapshot_name,
                language="python",
                env_vars={"AGENT_ROLE": agent_role, "STAGE": stage_name},
                labels={"task_id": task_id, "stage": stage_name, "platform": "openclaw-seo"},
                auto_stop_interval=30,
                auto_archive_interval=60,
                auto_delete_interval=120,
            ),
            timeout=120,
        )
        logger.info("[%s] Sandbox %s created for stage '%s'", task_id, sandbox.id, stage_name)

        files_to_upload = [
            FileUpload(source=script_path.read_bytes(), destination=f"/home/daytona/{script_path.name}"),
            FileUpload(source=json.dumps(input_data).encode(), destination="/home/daytona/input.json"),
        ]
        if common_path.exists():
            files_to_upload.append(FileUpload(source=common_path.read_bytes(), destination="/home/daytona/common.py"))
        if reqs_path.exists():
            files_to_upload.append(FileUpload(source=reqs_path.read_bytes(), destination="/home/daytona/requirements.txt"))

        await asyncio.to_thread(sandbox.fs.upload_files, files_to_upload)
        await asyncio.to_thread(sandbox.process.exec, "pip install -q -r /home/daytona/requirements.txt 2>/dev/null || true", cwd="/home/daytona", timeout=120)

        exec_result = await asyncio.to_thread(sandbox.process.exec, f"python /home/daytona/{script_path.name}", cwd="/home/daytona", timeout=300)
        if exec_result.exit_code != 0:
            raise RuntimeError(f"Script exited with code {exec_result.exit_code}: {exec_result.result[:500]}")

        output = exec_result.result.strip()
        json_start = output.rfind("{")
        json_end = output.rfind("}") + 1
        if json_start == -1 or json_end == 0:
            raise RuntimeError(f"No JSON found in output: {output[:200]}")

        finding = json.loads(output[json_start:json_end])
        FINDINGS_DIR.mkdir(parents=True, exist_ok=True)
        (FINDINGS_DIR / f"{stage_name}.finding.json").write_text(json.dumps(finding, indent=2))
        return finding

    finally:
        if sandbox:
            try:
                await asyncio.to_thread(daytona.delete, sandbox)
            except Exception as del_exc:
                logger.warning("[%s] Sandbox cleanup failed: %s", task_id, del_exc)


async def _start_dashboard_and_post(
    task: PipelineTask,
    notifier: MattermostNotifier,
) -> None:
    """Start the dashboard in a Daytona sandbox, get PDF, and post to Mattermost."""
    from dashboard_runner import (
        get_dashboard_status,
        get_pdf_report,
        start_dashboard,
        sync_findings,
    )

    task_id = task.task_id
    domain = task.config["domain"]

    # Start or sync dashboard
    dash = await get_dashboard_status()
    if dash["status"] != "running":
        try:
            dash = await start_dashboard(FINDINGS_DIR)
            logger.info("[%s] Dashboard started: %s", task_id, dash.get("preview_url"))
        except Exception as exc:
            logger.warning("[%s] Dashboard start failed: %s", task_id, exc)
            return
    else:
        await sync_findings(FINDINGS_DIR)
        logger.info("[%s] Findings synced to running dashboard", task_id)

    preview_url = dash.get("preview_url")
    task.dashboard_url = preview_url

    # Get PDF report
    pdf_bytes = None
    if preview_url:
        try:
            pdf_bytes = await get_pdf_report()
        except Exception as exc:
            logger.warning("[%s] PDF generation failed: %s", task_id, exc)

    # Post to Mattermost
    if pdf_bytes and preview_url:
        file_id = await notifier.upload_file_to_channel(
            pdf_bytes, f"seo-report-{domain}.pdf"
        )
        if file_id:
            await notifier.post_with_file(
                f"#### :bar_chart: Interactive Report Ready\n"
                f"**Dashboard:** {preview_url}\n"
                f":page_facing_up: **PDF Report attached**",
                file_id,
            )
        else:
            await notifier.notify_dashboard_ready(preview_url)
    elif preview_url:
        await notifier.notify_dashboard_ready(preview_url)


async def run_seo_pipeline(
    config: dict[str, Any],
    channel_id: str | None = None,
) -> PipelineTask:
    """Run the full SEO & marketing research pipeline.

    Pipeline stages:
      1. keyword_research (sequential)
      2. serp_analysis (sequential, depends on stage 1)
      3-7. competitor_analysis | content_audit | technical_seo |
           youtube_analysis | organic_search_analysis (parallel)
      8. assessment (sequential, aggregates all prior findings)

    After completion: starts dashboard in Daytona, generates PDF, posts to Mattermost.

    Args:
        config: Pipeline configuration with domain, seed_keywords, etc.
        channel_id: Mattermost channel ID for threaded progress updates.

    Returns:
        PipelineTask with results and status.
    """
    task_id = str(uuid.uuid4())[:8]
    task = PipelineTask(task_id, config)
    _tasks[task_id] = task

    notifier = MattermostNotifier(channel_id=channel_id)
    use_daytona = os.environ.get("USE_DAYTONA", "").strip() == "1"

    daytona = None
    if use_daytona:
        try:
            daytona = await _get_daytona_client()
        except Exception as exc:
            task.status = "failed"
            task.error = f"Daytona client init failed: {exc}"
            await notifier.notify_error(task_id, task.error)
            return task

    await notifier.notify_started(config["domain"], task_id)

    # Clear previous findings
    FINDINGS_DIR.mkdir(parents=True, exist_ok=True)
    for old in FINDINGS_DIR.glob("*.finding.json"):
        old.unlink()

    try:
        # Stage 1: Keyword Research
        kw_input = {
            "domain": config["domain"],
            "seed_keywords": config.get("seed_keywords", []),
            "locale": config.get("locale", "en-US"),
            "max_keywords": config.get("max_keywords", 50),
        }
        kw_finding = await _run_stage(daytona, task, "keyword_research", kw_input, notifier)
        if task.cancelled:
            task.status = "cancelled"
            return task

        # Stage 2: SERP Analysis (uses keywords from stage 1)
        serp_input = {
            "domain": config["domain"],
            "keywords": kw_finding.get("_keywords", []) if kw_finding else config.get("seed_keywords", []),
        }
        serp_finding = await _run_stage(daytona, task, "serp_analysis", serp_input, notifier)
        if task.cancelled:
            task.status = "cancelled"
            return task

        # Stages 3-7: Parallel (SEO + Marketing)
        parallel_inputs = {
            "competitor_analysis": {
                "domain": config["domain"],
                "competitors": config.get("competitors", []),
                "serp_data": serp_finding if serp_finding else {},
            },
            "content_audit": {
                "domain": config["domain"],
                "max_pages": config.get("max_pages_crawl", 20),
            },
            "technical_seo": {
                "domain": config["domain"],
            },
            "youtube_analysis": {
                "domain": config["domain"],
            },
            "organic_search_analysis": {
                "domain": config["domain"],
                "keywords": kw_finding.get("_keywords", []) if kw_finding else [],
            },
        }

        parallel_tasks = [
            _run_stage(daytona, task, stage, parallel_inputs[stage], notifier)
            for stage in [
                "competitor_analysis",
                "content_audit",
                "technical_seo",
                "youtube_analysis",
                "organic_search_analysis",
            ]
        ]
        await asyncio.gather(*parallel_tasks)

        if task.cancelled:
            task.status = "cancelled"
            return task

        # Stage 8: Assessment (aggregates all prior findings)
        assessment_input = {
            "domain": config["domain"],
            "findings": {name: finding for name, finding in task.findings.items()},
        }
        await _run_stage(daytona, task, "assessment", assessment_input, notifier)

        # Determine final status
        failed_stages = [s for s, d in task.stages.items() if d.get("status") == "failed"]
        if len(failed_stages) == len(STAGES):
            task.status = "failed"
            task.error = "All stages failed"
            await notifier.notify_error(task_id, task.error)
        else:
            task.status = "completed"
            task.completed_at = datetime.now(timezone.utc).isoformat()

            # Post summary
            summary_parts = []
            for stage_name, stage_data in task.stages.items():
                status = stage_data.get("status", "unknown")
                headline = stage_data.get("headline", "")
                if status == "completed" and headline:
                    summary_parts.append(f"- **{stage_name}**: {headline}")
                elif status == "failed":
                    summary_parts.append(f"- **{stage_name}**: :x: failed")

            await notifier.notify_complete(
                config["domain"],
                task_id,
                len(task.findings),
                "\n".join(summary_parts) if summary_parts else "No findings.",
            )

            # Start dashboard and post URL + PDF
            try:
                await _start_dashboard_and_post(task, notifier)
            except Exception as dash_exc:
                logger.warning("[%s] Dashboard/PDF post-completion failed: %s", task_id, dash_exc)

    except Exception as exc:
        task.status = "failed"
        task.error = str(exc)
        await notifier.notify_error(task_id, task.error)
        logger.exception("[%s] Pipeline failed", task_id)

    return task
